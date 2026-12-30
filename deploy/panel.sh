#!/usr/bin/env bash
# direct-panel — manage this installation:  status | health | keys | logs | update | backup | restore | uninstall | studio
# Works from anywhere:  direct-panel <command>   (installed as a symlink to this file by deploy/install.sh)
set -Eeuo pipefail
SELF="$(readlink -f "${BASH_SOURCE[0]}")"
ROOT="$(cd "$(dirname "$SELF")/.." && pwd)"
cd "$ROOT"
# shellcheck source=deploy/lib.sh
. "$ROOT/deploy/lib.sh"
LANG_UI=${DIRECT_LANG:-}
[ -f .install-meta ] && { [ -n "$LANG_UI" ] || LANG_UI=$(grep -m1 '^LANG_UI=' .install-meta | cut -d'"' -f2); }
LANG_UI=${LANG_UI:-en}; case $LANG_UI in en|fa) ;; *) LANG_UI=en;; esac
[ -f docker-compose.yml ] && [ -f .env ] || die no_install
[ "$(id -u)" = 0 ] || exec sudo -E bash "$SELF" "$@"

BK_DIR=${DIRECT_BACKUP_DIR:-/root/direct-panel-backups}
dc() { docker compose "$@"; }
envv() { grep -m1 "^$1=" .env | cut -d= -f2- || true; }
meta() { [ -f .install-meta ] && grep -m1 "^$1=" .install-meta | cut -d'"' -f2 || true; }
project() { dc config --format json 2>/dev/null | python3 -c 'import json,sys;print(json.load(sys.stdin)["name"])'; }
confirm() { # confirm <key> <word>
  [ "${ASSUME_YES:-0}" = 1 ] && return 0
  tty_ok || { echo "non-interactive: add --yes" >&2; return 1; }
  local a; read -r -p "$(t "$1") ($2): " a </dev/tty; [ "$a" = "$2" ] || { say cancelled; return 1; }
}
unit() { local u; u=$(meta UNIT); echo "${u:-direct-update}"; }
# backup crypto runs in the web image (it has `cryptography`); the host needs nothing extra. stdin -> stdout.
bkc() { local e=(); [ "$1" = dec ] && e=(-e DIRECT_BACKUP_KEY); dc run --rm -T --no-deps "${e[@]}" web python deploy/bkcrypt.py "$@"; }
is_enc() { [ "$(head -c 5 "$1" 2>/dev/null)" = DPBK1 ]; }

cmd_status() {
  printf '%s: %s/\n' "$(t st_url)" "$(envv PUBLIC_URL)"
  printf '%s: /%s/\n' "$(t st_admin)" "$(envv ADMIN_PATH)"
  local v; v=$(python3 -c "import json;print(json.load(open('.update/cfg.json')).get('installed','')[:10])" 2>/dev/null || true)
  printf '%s: %s\n\n' "$(t st_ver)" "${v:-$(git rev-parse --short HEAD 2>/dev/null || echo ?)}"
  dc ps
}

cmd_health() {  # read-only: prints the health report an operator (human or AI) needs. Changes nothing, prints no secrets.
  local url bad=0 code; url=$(envv PUBLIC_URL)
  echo "== containers"; dc ps --format '{{.Service}}: {{.Status}}'
  local up; up=$(dc ps --status running --format '{{.Service}}')
  for s in db web worker wa caddy; do case $'\n'$up$'\n' in *$'\n'$s$'\n'*) ;; *) echo "DOWN: $s"; bad=1;; esac; done
  code=$(curl -sk -m 15 -o /dev/null -w '%{http_code}' "$url/login/" 2>/dev/null || true); echo "== login page: ${code:-000} (expect 200)"; [ "$code" = 200 ] || bad=1
  echo "== accounts, queue, sending"
  dc exec -T web python manage.py shell -c "
from channels_ import whatsapp
from channels_.models import Account
from jobs.models import Job
from automation.models import Outbound
from core.models import Behavior
print('whatsapp:', (whatsapp.status() or {}).get('status'))
for a in Account.objects.order_by('kind', 'id'): print(a.kind + ':', 'connected' if a.active else 'DOWN (needs reconnect)', '-', a.username or '?')
if not Account.objects.exists(): print('no account connected yet')
print('jobs:', {s: Job.objects.filter(status=s).count() for s in ('queued', 'failed')})
print('outbound:', {s: Outbound.objects.filter(status=s).count() for s in ('pending', 'held', 'sent', 'failed', 'expired')})
print('bot paused:', Behavior.load().paused)
from core import health; s = health.snapshot()
print('server: disk free %s%% (%s GB), ram free %s of %s MB, load %s on %s cpu' % (s['disk_free_pct'], s['disk_free_gb'], s['ram_free_mb'], s['ram_total_mb'], s['load1'], s['cpus']))
print('PROBLEMS:', ', '.join(s['problems'])) if s['problems'] else None
for j in Job.objects.filter(status='failed').order_by('-id')[:3]: print('FAILED JOB', j.kind, ((j.error or '').strip().splitlines() or [''])[-1][:160])
for o in Outbound.objects.filter(status='failed').order_by('-id')[:3]: print('FAILED SEND', o.contact.account.kind, (o.error or '')[:160])
" 2>&1 | tail -20 || bad=1
  echo "== log errors (last 10 min)"
  local n; n=$(dc logs --since 10m web worker wa caddy 2>&1 | grep -ciE 'traceback|error' || true); echo "$n lines"; [ "${n:-0}" = 0 ] || { dc logs --since 10m web worker wa caddy 2>&1 | grep -iE 'traceback|error' | tail -3 | cut -c1-220; }
  echo "== disk / memory"; df -h / | tail -1 | awk '{print "disk used " $5 ", free " $4}'; free -m | awk 'NR==2{print "ram free " $7 " MB of " $2 " MB"}'
  return $bad
}

cmd_logs() { dc logs -f --tail=100 "$@"; }

cmd_keys() {  # the same questions as the installer; empty answers change nothing
  tty_ok || { echo "run this in a terminal" >&2; exit 1; }
  ZERNIO_KEY=; AI_URL=; AI_MODEL=; AI_KEY=; TG_TOKEN=; ADMIN_PASS=; DOMAIN=$(envv DEFAULT_SNI)
  say k_intro; ask_keys; apply_keys
}

cmd_update() {
  [ -d .update ] || { echo "The updater is not installed: bash deploy/install-updater.sh" >&2; exit 1; }
  local act=apply a=()
  for x in "$@"; do case $x in --check) act=check;; --force) a+=(--force);; --rollback) act=rollback;; esac; done
  DIRECT_ROOT="$ROOT" python3 "$ROOT/deploy/update.py" cli "$act" "${a[@]}"
}

# ---- backup: db + media + whatsapp session + keys, in ONE file (contains secrets: mode 600, kept outside the install folder)
make_backup() { # make_backup <outfile>
  local out=$1 stage proj img rc=0; stage=$(mktemp -d); chmod 700 "$stage"; proj=$(project)
  img=$(dc images db -q 2>/dev/null | head -n1); img=${img:-postgres:16-alpine}
  local prev; prev=$(trap -p EXIT)   # restore calls this too: keep its own EXIT trap afterwards
  bkstage=$stage; trap 'rm -rf "${bkstage:-}" "${rsdir:-}" "${rsdec:-}"' EXIT   # plaintext dump + .env copy never outlive a Ctrl-C
  _make_backup "$out" "$stage" "$proj" "$img" || rc=$?
  rm -rf "$stage"; bkstage=""; if [ -n "$prev" ]; then eval "$prev"; else trap - EXIT; fi; return $rc
}
_make_backup() {
  local out=$1 stage=$2 proj=$3 img=$4
  dc up -d db >/dev/null 2>&1 || true
  # every step checked explicitly: `set -e` is off inside a function called with `||`, and a half backup must never pass
  dc exec -T db pg_dump -U direct -d direct | gzip >"$stage/db.sql.gz" || { echo "database dump failed" >&2; return 1; }
  case "$(gunzip -c "$stage/db.sql.gz" | tail -n 5)" in *'PostgreSQL database dump complete'*) ;; *) echo "database dump is incomplete" >&2; return 1;; esac
  local v
  for v in media wa_auth; do
    docker volume inspect "${proj}_$v" >/dev/null 2>&1 || continue
    docker run --rm -v "${proj}_$v:/v:ro" -v "$stage:/o" "$img" tar czf "/o/$v.tgz" -C /v . || { echo "copy of $v failed" >&2; return 1; }
  done
  cp .env "$stage/env" || return 1
  { echo "created=$(date -u +%FT%TZ)"; echo "project=$proj"; echo "public_url=$(envv PUBLIC_URL)"; echo "commit=$(git rev-parse HEAD 2>/dev/null || true)"; } >"$stage/meta"
  mkdir -p "$(dirname "$out")"
  local pub; pub=$(envv BACKUP_PUBKEY)
  if [ -n "$pub" ]; then   # AES-256-GCM to the owner's public key: this server cannot read its own backups
    (umask 077; tar czf - -C "$stage" . | bkc enc "$pub" >"$out.part") && mv "$out.part" "$out" || { rm -f "$out.part"; return 1; }
  else
    warn bk_plain; (umask 077; tar czf "$out.part" -C "$stage" .) && mv "$out.part" "$out" || { rm -f "$out.part"; return 1; }
  fi
  chmod 600 "$out"
}

cmd_backup() {
  local ext=tgz; [ -n "$(envv BACKUP_PUBKEY)" ] && ext=tgz.enc
  local out=${1:-$BK_DIR/direct-$(date +%Y%m%d-%H%M%S).$ext}
  (umask 077; mkdir -p "$BK_DIR"); chmod 700 "$BK_DIR"
  say bk_run
  make_backup "$out" || die bk_fail "see above"
  ok bk_done "$out" "$(du -h "$out" | cut -f1)"
}

cmd_restore() {
  local f=${1:-}; [ -n "$f" ] || die rs_need
  [ -f "$f" ] || die rs_bad "not found"
  local plain=$f; rsdec=""; rsdir=""   # globals on purpose: the EXIT trap runs after this function returns, when locals are gone
  trap 'rm -rf "${rsdir:-}" "${rsdec:-}"' EXIT   # decrypted copies never outlive this command, whatever path it exits by
  if is_enc "$f"; then   # the private key is asked for here (hidden) or taken from env; never from argv, never stored
    if [ -z "${DIRECT_BACKUP_KEY:-}" ]; then tty_ok || die rs_key; read -rs -p "$(t rs_askkey): " DIRECT_BACKUP_KEY </dev/tty; echo; fi
    export DIRECT_BACKUP_KEY
    rsdec=$(mktemp -d); chmod 700 "$rsdec"; plain="$rsdec/backup.tgz"
    bkc dec <"$f" >"$plain" || die rs_bad "decryption failed (wrong key or damaged file)"
    unset DIRECT_BACKUP_KEY
  fi
  local names; names=$(tar tzf "$plain" 2>/dev/null) || die rs_bad "not a tar.gz"
  grep -qx './db.sql.gz\|db.sql.gz' <<<"$names" && grep -qx './env\|env' <<<"$names" || die rs_bad "db.sql.gz / env missing"
  warn rs_warn
  confirm confirm_yes YES || exit 1
  local proj img; rsdir=$(mktemp -d); chmod 700 "$rsdir"; proj=$(project)
  tar xzf "$plain" -C "$rsdir"
  img=$(dc images db -q 2>/dev/null | head -n1); img=${img:-postgres:16-alpine}
  say bk_run >/dev/null
  local safety; safety="$BK_DIR/pre-restore-$(date +%Y%m%d-%H%M%S).tgz"; [ -n "$(envv BACKUP_PUBKEY)" ] && safety=$safety.enc; mkdir -p "$BK_DIR"; chmod 700 "$BK_DIR"
  make_backup "$safety" || die bk_fail "safety copy; nothing was changed"
  dim bk_done "$safety" "$(du -h "$safety" | cut -f1)"
  dc stop web worker wa >/dev/null
  dc up -d db >/dev/null
  for _ in $(seq 1 30); do dc exec -T db pg_isready -U direct >/dev/null 2>&1 && break; sleep 2; done
  dc exec -T db psql -v ON_ERROR_STOP=1 -q -U direct -d direct -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;" >/dev/null
  gunzip -c "$rsdir/db.sql.gz" | dc exec -T db psql -v ON_ERROR_STOP=1 -q -U direct -d direct >/dev/null
  local v
  for v in media wa_auth; do
    [ -f "$rsdir/$v.tgz" ] || continue
    docker volume create "${proj}_$v" >/dev/null
    docker run --rm -v "${proj}_$v:/v" -v "$rsdir:/i:ro" "$img" sh -c "find /v -mindepth 1 -delete; tar xzf /i/$v.tgz -C /v"
  done
  # encrypted values in the database need the ORIGINAL Fernet key; every other key of this server stays as it is
  local fk; fk=$(grep -m1 '^FERNET_KEY=' "$rsdir/env" | cut -d= -f2-)
  if [ -n "$fk" ] && [ "$fk" != "$(envv FERNET_KEY)" ]; then
    cp -p .env ".env.pre-restore"
    FK="$fk" python3 - <<'PY'
import os, re
s = open(".env").read()
s = re.sub(r"(?m)^FERNET_KEY=.*$", lambda m: "FERNET_KEY=" + os.environ["FK"], s)
open(".env", "w").write(s)
PY
  fi
  dc up -d --force-recreate web worker wa >/dev/null
  local code=0
  for _ in $(seq 1 60); do
    code=$(dc exec -T web python -c "import urllib.request as u,urllib.error as e
try: print(u.urlopen('http://127.0.0.1:8000/login/',timeout=4).status)
except e.HTTPError as x: print(x.code)
except Exception: print(0)" 2>/dev/null || echo 0); [ "${code:-0}" -ge 200 ] && [ "${code:-0}" -lt 500 ] && break; sleep 3
  done
  [ "${code:-0}" -ge 200 ] || { echo "panel did not start; the safety copy is $safety" >&2; exit 1; }
  dc exec -T web python manage.py configure --webhook >/dev/null 2>&1 || true
  ok rs_done
}

cmd_backup_key() {  # new key pair: the PUBLIC half goes into .env, the PRIVATE half is shown once on the terminal only (not logged)
  tty_ok || die bk_keytty
  if [ -n "$(envv BACKUP_PUBKEY)" ]; then warn bk_keyold; confirm confirm_yes YES || exit 1; fi
  local pair priv pub; pair=$(dc run --rm -T --no-deps web python deploy/bkcrypt.py keygen) || die bk_fail keygen
  read -r priv pub <<<"$pair"
  [[ $priv == DPK1-* && $pub == DPP1-* ]] || die bk_fail keygen
  cp -p .env .env.bak-key
  python3 - "$pub" <<'PY'
import re, sys
s = open(".env").read()
s = re.sub(r"(?m)^BACKUP_PUBKEY=.*\n?", "", s).rstrip("\n") + "\nBACKUP_PUBKEY=" + sys.argv[1] + "\n"
open(".env", "w").write(s)
PY
  chmod 600 .env; rm -f .env.bak-key
  { printf '\n%s\n\n    %s\n\n%s\n' "$(t bk_keyshow)" "$priv" "$(t bk_keysave)"; } >/dev/tty
  ok bk_keyok
}

cmd_uninstall() {
  local purge=0
  for x in "$@"; do case $x in --purge) purge=1;; esac; done
  say un_intro
  printf '  • %s\n  • %s\n  • %s\n' "$(t un_l1)" "$(t un_l2)" "$(t un_l3)"
  if [ "$purge" = 1 ]; then
    printf '  • %s%s%s\n' "$C_R" "$(t un_l4 "$ROOT")" "$C_0"
    confirm un_type DELETE || exit 1
    local fin; fin="$BK_DIR/final-$(date +%Y%m%d-%H%M%S).tgz"; [ -n "$(envv BACKUP_PUBKEY)" ] && fin=$fin.enc; (umask 077; mkdir -p "$BK_DIR"); chmod 700 "$BK_DIR"
    make_backup "$fin" && ok un_backup "$fin" || { echo "final backup failed; nothing was removed" >&2; exit 1; }
  else
    dim un_keep "$ROOT"
    confirm confirm_yes YES || exit 1
  fi
  local ports; ports=$(meta FW_ADDED)
  bash "$ROOT/deploy/install-updater.sh" --remove 2>/dev/null || true
  if [ "$purge" = 1 ]; then dc down -v --rmi local --remove-orphans; else dc down --rmi local --remove-orphans; fi
  if [ -n "$ports" ] && command -v ufw >/dev/null; then for p in $ports; do ufw delete allow "$p/tcp" >/dev/null 2>&1 || true; done; fi
  [ "$(readlink -f /usr/local/bin/direct-panel 2>/dev/null || true)" = "$SELF" ] && rm -f /usr/local/bin/direct-panel
  if [ "$purge" = 1 ]; then
    [ -f "$ROOT/manage.py" ] && [ -f "$ROOT/docker-compose.yml" ] && [ "$ROOT" != / ] && [ "$ROOT" != "$HOME" ] || { echo "refusing to delete $ROOT" >&2; exit 1; }
    cd /; rm -rf -- "$ROOT"; rm -f /var/log/direct-panel-install.log
    ok un_done; exit 0
  fi
  ok un_done; say un_kept "$ROOT"
}

ASSUME_YES=0; _a=()
for x in "$@"; do if [ "$x" = --yes ] || [ "$x" = -y ]; then ASSUME_YES=1; else _a+=("$x"); fi; done
set -- "${_a[@]}"
case ${1:-help} in
  status) shift; cmd_status;;
  logs) shift; cmd_logs "$@";;
  health) shift; cmd_health;;
  keys) shift; cmd_keys;;
  update) shift; cmd_update "$@";;
  backup) shift; cmd_backup "$@";;
  backup-key) shift; cmd_backup_key;;
  restore) shift; cmd_restore "$@";;
  uninstall|remove) shift; cmd_uninstall "$@";;
  studio) shift; dc exec -T web python manage.py studio "$@";;   # bridge for this server's Hermes agent (hermes/direct-panel-studio)
  help|-h|--help) say usage; for k in c_status c_health c_keys c_logs c_update c_backup c_bkkey c_restore c_uninstall c_studio; do printf '  %s\n' "$(t "$k")"; done
    printf '\n  update --check | --force | --rollback      restore FILE --yes      uninstall [--purge] [--yes]\n';;
  *) die need_arg "$1";;
esac
