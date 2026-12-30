#!/usr/bin/env python3
"""Host-side updater for the panel (runs as root, started by systemd when a request file appears in .update/inbox/).

The containers are hardened (no docker, no git, no root), so the panel only writes a small JSON request; this script
re-validates it, pulls the code from GitHub, backs up, rebuilds, restarts, checks health and rolls back on failure.
Progress is written to .update/state.json, which the panel reads.   Usage:  update.py | update.py cli ... | update.py digest DIR

Trust model: only the official repository, only release tags vX.Y.Z whose SSH signature verifies against deploy/allowed_signers of
the INSTALLED copy, and whose signed message carries the SHA-256 of the whole file tree. Older releases are refused (no downgrade).
"""
import hashlib
import base64
import datetime as dt
import fcntl
import gzip
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

ROOT = os.path.realpath(os.environ.get("DIRECT_ROOT") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PRIV = os.path.join(ROOT, ".update")                 # root only: token, source checkout, backups
IPC = os.path.join(PRIV, "ipc")                      # the ONLY part the panel container sees: inbox/ + state.json
INBOX, STATE = os.path.join(IPC, "inbox"), os.path.join(IPC, "state.json")
WORK, BACK, CFG, LOCK = (os.path.join(PRIV, x) for x in ("work", "backups", "cfg.json", "lock"))
SRC = os.path.join(WORK, "src")
NO_DOCKER = os.environ.get("DIRECT_UPDATE_NO_DOCKER") == "1"          # tests only
LOCAL = os.environ.get("DIRECT_UPDATE_ALLOW_LOCAL") == "1"               # tests only: a file:// upstream and another panel uid
OFFICIAL = "https://github.com/babak021/direct"
REPO = (os.environ.get("DIRECT_UPDATE_REPO", "") if LOCAL else "") or OFFICIAL
PANEL_UID = int(os.environ.get("DIRECT_PANEL_UID", "10001")) if LOCAL else 10001   # the web container user; owns inbox/, nobody else may
SIGNERS = os.path.join(ROOT, "deploy", "allowed_signers")
TAG_RE = re.compile(r"v(\d{1,4})\.(\d{1,4})\.(\d{1,4})")
REQ_KEYS = {"id", "action", "token", "clear_token", "force"}
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{10,255}")
EXCLUDES = ["/.git", "/.update", "/.env", "/.install-meta", "/wa/node_modules", "/frontend/node_modules", "/design", "/.hermes", "__pycache__", "*.pyc", "/.hermes", "/.coverage", "/.ruff_cache", "/.venv", "/docker-compose.override.yml"]
NEED = ["manage.py", "docker-compose.yml", "Dockerfile", "requirements.txt", "deploy/update.py", "deploy/allowed_signers", "direct/settings.py"]
KEEP_BACKUPS = 5
S = {}
TOKEN = ""


def version(base):
    """VERSION file -> (text, tuple). Missing/garbled -> ("", ())."""
    try:
        with open(os.path.join(base, "VERSION")) as f:
            v = f.read(40).strip()
    except OSError:
        return "", ()
    return (v, tuple(int(x) for x in v.split("."))) if re.fullmatch(r"\d{1,4}(\.\d{1,4}){0,4}", v) else ("", ())


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _atomic(path, obj, mode, gid=None):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".w")
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.chmod(tmp, mode)
    if gid is not None and os.geteuid() == 0:
        os.chown(tmp, 0, gid)
    os.replace(tmp, path)


def save(**kw):
    S.update(kw, updated=now())
    _atomic(STATE, S, 0o640, PANEL_UID)                   # readable by root and the panel group only


def cfg():
    try:
        with open(CFG) as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def put_cfg(**kw):
    c = cfg(); c.update(kw)
    _atomic(CFG, c, 0o600)
    return c


def clean(s):
    s = str(s)
    return s.replace(TOKEN, "***") if TOKEN else s


def log(msg):
    S.setdefault("log", []).append(f"{dt.datetime.now().strftime('%H:%M:%S')}  {clean(msg)}"[:300])
    S["log"] = S["log"][-80:]
    save()


def sh(cmd, check=True, timeout=1800, log_out=True, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=kw.pop("cwd", ROOT), **kw)
    out = clean((r.stdout or "") + (r.stderr or "")).strip()
    if out and log_out:
        for line in out.splitlines()[-6:]:
            log("  " + line)
    if check and r.returncode:
        raise RuntimeError(f"{os.path.basename(cmd[0])} {cmd[1] if len(cmd) > 1 else ''} failed ({r.returncode})")
    return r


def git(args, auth=True, **kw):
    pre = ["-c", "core.hooksPath=/dev/null", "-c", "protocol.version=2"]
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": WORK, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1"}
    if auth and TOKEN:   # through the environment, never argv: /proc/<pid>/cmdline is readable by every local user
        env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="http.extraHeader",
                   GIT_CONFIG_VALUE_0="Authorization: Basic " + base64.b64encode(f"x-access-token:{TOKEN}".encode()).decode())
    env["GIT_ALLOW_PROTOCOL"] = "file:https" if LOCAL else "https"
    return sh(["git", *pre, *args], env=env, timeout=300, **kw)


def compose(*args, **kw):
    return sh(["docker", "compose", *args], **kw)


# ---------- request intake --------------------------------------------------
def read_request(path):
    """Sender check: a regular, single-link, 0600 file owned by the panel uid. Payload: exact keys and types, nothing else."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > 4096 or st.st_uid != PANEL_UID or st.st_mode & 0o077 or st.st_nlink != 1:
            return None
        with os.fdopen(fd, "rb", closefd=False) as f:
            r = json.loads(f.read(4097))
    finally:
        os.close(fd)
    if not isinstance(r, dict) or not set(r) <= REQ_KEYS or r.get("action") not in ("check", "apply", "rollback", "config"):
        return None
    rid, token = r.get("id", ""), r.get("token", "")
    if not isinstance(rid, str) or not re.fullmatch(r"[A-Za-z0-9]{1,32}", rid) or not isinstance(token, str) or (token and not TOKEN_RE.fullmatch(token)):
        return None
    if not all(isinstance(r.get(k, False), bool) for k in ("clear_token", "force")):
        return None
    return {"id": rid, "action": r["action"], "token": token, "clear_token": r.get("clear_token", False), "force": r.get("force", False)}


# ---------- steps -----------------------------------------------------------
def ver(tag):
    m = TAG_RE.fullmatch(tag or "")
    return tuple(map(int, m.groups())) if m else (-1,)


def tree_digest(d):
    """SHA-256 over every file path + content (no .git). The release tool writes it into the signed tag; we recompute it."""
    h = hashlib.sha256()
    for root, dirs, files in os.walk(d):
        dirs[:] = sorted(x for x in dirs if not (root == d and x == ".git"))
        for n in sorted(files + [x for x in dirs if os.path.islink(os.path.join(root, x))]):
            p = os.path.join(root, n)
            h.update(os.path.relpath(p, d).encode() + b"\0")
            if os.path.islink(p):
                h.update(b"L" + os.readlink(p).encode())
            else:
                with open(p, "rb") as f:
                    h.update(hashlib.sha256(f.read()).digest())
    return h.hexdigest()


def latest_tag():
    out = git(["ls-remote", "--tags", "--refs", REPO, "refs/tags/v*"], log_out=False).stdout
    tags = [ref for ref in (line.rsplit("refs/tags/", 1)[-1] for line in out.splitlines()) if TAG_RE.fullmatch(ref)]
    return max(tags, key=ver) if tags else ""


def verify(src, tag, signers=None):
    """Signature by a key in allowed_signers, tag object really named `tag`, and the signed sha256 matches the files."""
    signers = signers or SIGNERS
    if not os.path.isfile(signers):
        raise RuntimeError("کلید امضای نسخه‌ها (deploy/allowed_signers) روی سرور نیست")
    r = git(["-C", src, "-c", "gpg.format=ssh", "-c", f"gpg.ssh.allowedSignersFile={signers}", "verify-tag", tag], auth=False, check=False)
    if r.returncode:
        raise RuntimeError(f"امضای نسخهٔ {tag} معتبر نیست؛ نصب نشد")
    body = git(["-C", src, "cat-file", "tag", tag], auth=False, log_out=False).stdout
    if f"\ntag {tag}\n" not in "\n" + body:
        raise RuntimeError("نام نسخه با امضا نمی‌خواند")
    m = re.search(r"^sha256: ([0-9a-f]{64})$", body, re.M)
    if not m or m.group(1) != tree_digest(src):
        raise RuntimeError("چک‌سام SHA-256 فایل‌ها با نسخهٔ امضاشده یکی نیست؛ نصب نشد")


def sync():
    tag = latest_tag()
    if not tag:
        raise RuntimeError("در مخزن رسمی هنوز نسخهٔ امضاشده (vX.Y.Z) منتشر نشده است")
    os.makedirs(WORK, mode=0o700, exist_ok=True)
    if git(["-C", SRC, "remote", "get-url", "origin"], check=False, auth=False, log_out=False).stdout.strip() != REPO:
        shutil.rmtree(SRC, ignore_errors=True)
        os.makedirs(SRC)
        git(["init", "-q", SRC], auth=False)
        git(["-C", SRC, "remote", "add", "origin", REPO], auth=False)
    git(["-C", SRC, "fetch", "--depth", "1", "--no-tags", "origin", f"+refs/tags/{tag}:refs/tags/{tag}"])
    git(["-C", SRC, "reset", "--hard", "-q", f"refs/tags/{tag}^{{commit}}"], auth=False)
    git(["-C", SRC, "clean", "-fdxq"], auth=False)
    verify(SRC, tag)
    if "v" + version(SRC)[0] != tag:
        raise RuntimeError(f"فایل VERSION با نام نسخهٔ {tag} یکی نیست؛ نصب نشد")
    g = lambda *a: git(["-C", SRC, *a], auth=False, log_out=False).stdout.strip()
    return {"tag": tag, "sha": g("rev-parse", "HEAD"), "subject": g("log", "-1", "--format=%s")[:200], "date": g("log", "-1", "--format=%cI")}


CAPS = {"caddy": {"NET_BIND_SERVICE"}, "db": {"CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID"}}   # what the shipped compose file needs, nothing more


def compose_policy(conf):
    """-> list of problems in a `docker compose config --format json` result. A release may not widen the containers' power."""
    bad = [f"top-level {k}" for k in ("secrets", "configs") if conf.get(k)]   # file: entries read host files
    bad += [f"volume {n}: driver_opts" for n, v in (conf.get("volumes") or {}).items() if isinstance(v, dict) and v.get("driver_opts")]
    allowed_binds = {os.path.join(ROOT, "Caddyfile"), os.path.join(ROOT, ".update", "ipc")}
    for name, svc in (conf.get("services") or {}).items():
        if svc.get("privileged"):
            bad.append(f"{name}: privileged")
        for k in ("network_mode", "pid", "ipc", "userns_mode", "uts", "cgroup"):
            if str(svc.get(k) or "").startswith(("host", "container:")):
                bad.append(f"{name}: {k}={svc.get(k)}")
        if {str(c).removeprefix("CAP_") for c in svc.get("cap_add") or []} - CAPS.get(name, set()):
            bad.append(f"{name}: cap_add")
        if svc.get("devices"):
            bad.append(f"{name}: devices")
        for opt in svc.get("security_opt") or []:
            if "unconfined" in opt:
                bad.append(f"{name}: {opt}")
        for v in svc.get("volumes") or []:
            src = os.path.realpath(v.get("source") or "") if v.get("type") == "bind" else ""
            if src and src not in allowed_binds:   # only the two known files; never ./deploy, ./.env or the updater state
                bad.append(f"{name}: mounts {src}")
    return bad


def sanity():
    missing = [f for f in NEED if not os.path.isfile(os.path.join(SRC, f))]
    if missing:
        raise RuntimeError("فایل‌های ضروری در مخزن نیست: " + "، ".join(missing))
    code = [os.path.join(SRC, x) for x in ("core", "direct", "automation", "channels_", "inbox", "publishing", "insights", "crm", "jobs") if os.path.isdir(os.path.join(SRC, x))]
    sh([sys.executable, "-m", "compileall", "-q", "-f", *code])
    if not NO_DOCKER:
        conf = json.loads(sh(["docker", "compose", "-f", os.path.join(SRC, "docker-compose.yml"), "--project-directory", ROOT, "config", "--format", "json"], log_out=False).stdout)
        bad = compose_policy(conf)
        if bad:
            raise RuntimeError("docker-compose.yml نسخهٔ جدید دسترسی غیرمجاز می‌خواهد: " + "، ".join(bad[:5]))


def env_value(key):
    try:
        with open(os.path.join(ROOT, ".env")) as f:
            for line in f:
                if line.startswith(key + "="):
                    return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def backup():
    base = time.strftime("%Y%m%d-%H%M%S")
    name, n = base, 1
    while os.path.exists(os.path.join(BACK, name)):
        n += 1
        name = f"{base}-{n}"
    d = os.path.join(BACK, name)
    os.makedirs(d, mode=0o700)
    if not NO_DOCKER:
        log("پشتیبان پایگاه داده…")
        p = subprocess.run(["docker", "compose", "exec", "-T", "db", "pg_dump", "-U", "direct", "direct"], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=900)
        if p.returncode or not p.stdout:
            raise RuntimeError("پشتیبان پایگاه داده ممکن نشد؛ به‌روزرسانی انجام نشد")
        dump = gzip.compress(p.stdout)
        pub, tool = env_value("BACKUP_PUBKEY"), os.path.join(SRC, "deploy", "bkcrypt.py")
        if pub and os.path.isfile(tool):          # encrypted to the owner's key (never auto-restored, so the server needs no private key)
            e = subprocess.run(["docker", "compose", "run", "--rm", "-T", "--no-deps", "-v", f"{tool}:/tmp/bkcrypt.py:ro", "web", "python", "/tmp/bkcrypt.py", "enc", pub],
                               cwd=ROOT, input=dump, capture_output=True, timeout=900)
            if e.returncode or not e.stdout.startswith(b"DPBK1"):
                raise RuntimeError("رمزنگاری پشتیبان پایگاه داده ممکن نشد؛ به‌روزرسانی انجام نشد")
            name_db, dump = "db.sql.gz.enc", e.stdout
        else:
            name_db = "db.sql.gz"
        fd = os.open(os.path.join(d, name_db), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as out:
            out.write(dump)
    log("پشتیبان کد…")                              # .env is never in it: the updater never changes .env, and secrets stay out of copies
    sh(["tar", "czf", os.path.join(d, "code.tgz"), "-C", ROOT, "--exclude=./.update", "--exclude=./.git", "--exclude=./.env", "--exclude=./.env.*",
        "--exclude=./wa/node_modules", "--exclude=./frontend/node_modules", "."])
    os.chmod(os.path.join(d, "code.tgz"), 0o600)
    for old in sorted(os.listdir(BACK), key=lambda x: os.path.getmtime(os.path.join(BACK, x)))[:-KEEP_BACKUPS]:
        shutil.rmtree(os.path.join(BACK, old), ignore_errors=True)
    return name


def backups():
    out = []
    for n in sorted(os.listdir(BACK), key=lambda x: os.path.getmtime(os.path.join(BACK, x)), reverse=True) if os.path.isdir(BACK) else []:
        p = os.path.join(BACK, n, "code.tgz")
        if os.path.isfile(p):
            out.append({"name": n, "mb": round(os.path.getsize(p) / 1048576, 1), "db": any(os.path.isfile(os.path.join(BACK, n, x)) for x in ("db.sql.gz", "db.sql.gz.enc"))})
    return out[:KEEP_BACKUPS]


def fix_modes():
    """A GitHub checkout may store scripts as 644; the `direct-panel` command and the systemd unit need them executable."""
    d = os.path.join(ROOT, "deploy")
    for n in os.listdir(d) if os.path.isdir(d) else []:
        if n.endswith((".sh", ".py")):
            os.chmod(os.path.join(d, n), 0o755)
    for n in ("install.sh",):
        if os.path.isfile(os.path.join(ROOT, n)):
            os.chmod(os.path.join(ROOT, n), 0o755)


def put_files(frm):
    cmd = ["rsync", "-a", "--checksum", "--delete", "--safe-links", "--no-owner", "--no-group"] + [f"--exclude={e}" for e in EXCLUDES] + [frm.rstrip("/") + "/", ROOT + "/"]
    sh(cmd)
    fix_modes()


def digest(path):
    try:
        with open(path, "rb") as f:
            return __import__("hashlib").sha256(f.read()).hexdigest()
    except OSError:
        return ""


def restart(names):
    compose("build", "web", "worker", "wa") if "build" in names else None
    compose("up", "-d", "--force-recreate", *[n for n in names if n != "build"])


HEALTH_PY = ("import urllib.request as u, urllib.error as e\n"
             "try: print(u.urlopen('http://127.0.0.1:8000/login/', timeout=5).status)\n"
             "except e.HTTPError as x: print(x.code)\n"
             "except Exception: print(0)")


def _services_ok():
    q = lambda *a: subprocess.run(["docker", "compose", *a], cwd=ROOT, capture_output=True, text=True, timeout=30).stdout
    raw = q("ps", "-a", "--format", "json").strip()
    rows = json.loads(raw) if raw.startswith("[") else [json.loads(x) for x in raw.splitlines()]   # older compose prints one array
    up = {r["Service"] for r in rows if r.get("State") == "running" and r.get("Health") != "unhealthy"}
    want = set(q("config", "--services").split())
    return bool(want) and want <= up


def healthy(wait=300):
    end = time.time() + wait
    while time.time() < end:
        try:   # every docker call bounded: a stuck daemon must end in a rollback, not a hang
            r = subprocess.run(["docker", "compose", "exec", "-T", "web", "python", "-c", HEALTH_PY], cwd=ROOT, capture_output=True, text=True, timeout=30)
            if r.stdout.strip().isdigit() and 200 <= int(r.stdout.strip()) < 500:   # 403 before setup is still a working Django
                time.sleep(15)                                   # catch a crash loop right after start
                return _services_ok()
        except subprocess.TimeoutExpired:
            pass
        time.sleep(5)
    return False


def finish_ok(tag, subject):
    put_cfg(installed=tag, installed_at=now(), subject=subject)
    save(installed=tag, installed_at=now(), installed_subject=subject, installed_version=version(ROOT)[0], available=False)
    if os.path.isdir(os.path.join(ROOT, ".git")) and not NO_DOCKER:
        subprocess.run(["git", "add", "-A"], cwd=ROOT, capture_output=True)
        subprocess.run(["git", "-c", "user.name=updater", "-c", "user.email=updater@local", "commit", "-qm", f"update to {tag}: {subject}"], cwd=ROOT, capture_output=True)


def do_apply(r, rollback_from=None):
    c = cfg()
    if rollback_from:
        save(phase="rollback", msg="بازگشت به نسخهٔ قبل…")
        tmp = tempfile.mkdtemp(dir=WORK)
        sh(["tar", "xzf", os.path.join(BACK, rollback_from, "code.tgz"), "-C", tmp])
        put_files(tmp)
        shutil.rmtree(tmp, ignore_errors=True)
        if not NO_DOCKER:
            restart(["build", "web", "worker", "wa", "caddy"])
            ok = healthy()
        else:
            ok = True
        save(phase="done" if ok else "failed", ok=ok, msg="به نسخهٔ قبل برگشت." if ok else "بازگشت انجام شد ولی سرویس سالم بالا نیامد؛ لاگ را ببینید.")
        return
    save(phase="fetching", msg="دریافت و بررسی امضای آخرین نسخه از GitHub…", ok=None)
    info = sync()
    save(remote=info["tag"], remote_subject=info["subject"], remote_at=info["date"], remote_version=info["tag"][1:], checked_at=now())
    if ver(info["tag"]) < ver(c.get("installed")):
        raise RuntimeError(f"نسخهٔ {info['tag']} قدیمی‌تر از نسخهٔ نصب‌شده است؛ نصب نشد")
    if info["tag"] == c.get("installed") and not r["force"]:
        save(phase="uptodate", ok=True, msg="نسخهٔ شما همین حالا به‌روز است.")
        return
    save(phase="checking", msg="بررسی فایل‌های نسخهٔ جدید…")
    sanity()
    save(phase="backup", msg="گرفتن پشتیبان پیش از به‌روزرسانی…")
    name = backup()
    save(backups=backups(), last_backup=name)
    caddy_before = digest(os.path.join(ROOT, "Caddyfile"))
    try:
        save(phase="building", msg="کپی فایل‌ها و ساخت نسخهٔ جدید (چند دقیقه)…")
        put_files(SRC)
        if NO_DOCKER:
            finish_ok(info["tag"], info["subject"]); save(phase="done", ok=True, msg="انجام شد."); return
        compose("pull", "--ignore-buildable", "--ignore-pull-failures", check=False)   # fresh caddy/postgres/... images
        compose("build", "--pull", "web", "worker", "wa")
        save(phase="restarting", msg="راه‌اندازی مجدد سرویس‌ها…")
        compose("up", "-d", "--remove-orphans")                       # recreates only services whose image or config changed
        if digest(os.path.join(ROOT, "Caddyfile")) != caddy_before:   # a mounted file: compose cannot see that it changed
            compose("up", "-d", "--force-recreate", "caddy")
        save(phase="verifying", msg="بررسی سلامت پنل…")
        if not healthy():
            raise RuntimeError("پنل بعد از به‌روزرسانی سالم بالا نیامد")
    except Exception as e:  # noqa: BLE001 - any failure -> put the old code back
        log(f"خطا: {e}")
        save(phase="rollback", msg="خطا پیش آمد؛ بازگشت خودکار به نسخهٔ قبل…")
        try:
            do_apply(r, rollback_from=name)
        finally:
            save(phase="rolled_back", ok=False, msg=f"به‌روزرسانی ناموفق بود و نسخهٔ قبل برگردانده شد ({clean(e)[:160]}). پشتیبان دیتابیس: {name}")
        return
    finish_ok(info["tag"], info["subject"])
    save(phase="done", ok=True, installed=info["tag"], msg="به‌روزرسانی انجام شد.")


def handle(r):
    global TOKEN
    c = cfg()
    if r["clear_token"]:
        c = put_cfg(token="")
    if r["token"]:
        c = put_cfg(token=r["token"])
    TOKEN = c.get("token") or ""
    save(id=r["id"], repo=REPO, has_token=bool(TOKEN), installed=c.get("installed", ""), installed_at=c.get("installed_at", ""), installed_subject=c.get("subject", ""),
         installed_version=version(ROOT)[0],
         backups=backups(), log=[])
    if r["action"] == "config":
        save(phase="idle", ok=True, msg="تنظیمات ذخیره شد.")
        return
    try:
        if r["action"] == "check":
            save(phase="fetching", msg="بررسی نسخهٔ جدید…", ok=None)
            info = sync()
            new = ver(info["tag"]) > ver(c.get("installed"))
            save(remote=info["tag"], remote_subject=info["subject"], remote_at=info["date"], remote_version=info["tag"][1:], checked_at=now(), phase="idle", ok=True,
                 msg="نسخهٔ جدید آماده است." if new else "نسخهٔ شما به‌روز است.", available=new)
        elif r["action"] == "apply":
            do_apply(r)
        elif r["action"] == "rollback":
            b = backups()
            if not b:
                save(phase="failed", ok=False, msg="پشتیبانی برای بازگشت وجود ندارد.")
            else:
                do_apply(r, rollback_from=b[0]["name"])
    except Exception as e:  # noqa: BLE001
        log(f"خطا: {e}")
        save(phase="failed", ok=False, msg=f"انجام نشد: {clean(e)[:200]}")
    save(backups=backups())


def prepare():
    for p in (PRIV, IPC, INBOX, WORK, BACK):
        os.makedirs(p, exist_ok=True)
    os.chmod(PRIV, 0o700); os.chmod(WORK, 0o700); os.chmod(BACK, 0o700)
    os.chmod(IPC, 0o750); os.chmod(INBOX, 0o700)        # ipc: root + panel group; inbox: the panel uid only (root reads it anyway)
    if os.geteuid() == 0:
        os.chown(IPC, 0, PANEL_UID); os.chown(INBOX, PANEL_UID, PANEL_UID)


def cli(argv):
    """update.py cli <check|apply|rollback|config> [--token T] [--force] [--installed vX.Y.Z]  -> prints progress, exit 0 when ok."""
    import argparse
    a = argparse.ArgumentParser(prog="update.py cli")
    a.add_argument("action", choices=("check", "apply", "rollback", "config"))
    a.add_argument("--token", default=os.environ.get("GITHUB_TOKEN", ""))
    a.add_argument("--force", action="store_true"); a.add_argument("--installed", default="", help="record this release tag as installed (used by the installer)")
    o = a.parse_args(argv)
    prepare()
    lock = open(LOCK, "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("another update is running", file=sys.stderr); return 2
    r = {"id": "cli", "action": o.action, "token": o.token, "clear_token": False, "force": o.force}
    if (o.token and not TOKEN_RE.fullmatch(o.token)) or (o.installed and not TAG_RE.fullmatch(o.installed)):
        print("invalid token / release tag", file=sys.stderr); return 2
    if o.installed:
        put_cfg(installed=o.installed, installed_at=now())
    try:
        with open(STATE) as f:
            S.update(json.load(f))
    except (OSError, ValueError):
        pass
    seen = [0]
    real = save
    def echo(**kw):
        real(**kw)
        for line in S.get("log", [])[seen[0]:]:
            print(line)
        seen[0] = len(S.get("log", []))
        if kw.get("msg"):
            print(">>", kw["msg"])
    globals()["save"] = echo
    handle(r)
    return 0 if S.get("ok") is not False and S.get("phase") not in ("failed", "rolled_back") else 1


def run():
    prepare()
    lock = open(LOCK, "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)                     # wait for a running update: leaving at once would restart this unit in a loop
    except OSError:
        return 0
    try:
        with open(STATE) as f:
            S.update(json.load(f))
    except (OSError, ValueError):
        pass
    for _ in range(20):
        names = sorted(n for n in os.listdir(INBOX) if n.endswith(".json") and not n.startswith("."))
        if not names:
            break
        for n in names:
            p = os.path.join(INBOX, n)
            try:
                r = read_request(p)
            except (OSError, ValueError):
                r = None
            try:
                os.unlink(p)
            except IsADirectoryError:   # a directory named x.json would re-trigger the path unit forever
                shutil.rmtree(p, ignore_errors=True)
            except OSError:
                pass
            if r:
                handle(r)
            else:
                save(phase="failed", ok=False, msg="درخواست نامعتبر بود و نادیده گرفته شد.")
    return 0


def _terminated(*_a):
    raise RuntimeError("terminated by a stop request")   # turns SIGTERM into an exception: the except-block rolls back


def main(argv):
    import signal
    signal.signal(signal.SIGTERM, _terminated)
    signal.signal(signal.SIGINT, _terminated)     # Ctrl-C rolls back too
    signal.signal(signal.SIGHUP, signal.SIG_IGN)  # a dropped SSH session must not leave a half-installed tree
    if argv[:1] == ["cli"]:
        return cli(argv[1:])
    if argv[:1] == ["digest"] and len(argv) == 2:          # used by the release tool
        print(tree_digest(argv[1])); return 0
    return run()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
