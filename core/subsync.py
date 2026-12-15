"""Speech-synced subtitles: word timings heard by the server's Hermes -> editor subtitle blocks.

build(heard, script, duration) -> [{"s","e","t","w"}]
- heard:  [{"w": word, "s": sec, "e": sec, "k"?: "key|xl|box|ul"}] from speech recognition (any language, Persian first).
- script: optional text the user typed. When given, ITS words are shown (correct spelling) and each gets the time of the heard
          word it lines up with (banded alignment that tolerates misheard words and Persian half-space splits); words nobody
          heard get times interpolated between their neighbours.
- t uses the editor markup (*key* **xl** [box] _ul_ |); w = [start, end] per word, so the editor reveals words on the voice.
"""
import difflib
import re

STOP = set("و در به از که را با این آن یا تا برای هم اگر من تو ما شما او ایشان یک هر می نمی است هست بود شد کرد کن".split())
END = re.compile(r"[.!?؟…;:]$")
SOFT = re.compile(r"[،,]$")
MARK = re.compile(r"[*\[\]_|]")
FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
LEVELS = {"key", "xl", "box", "ul"}
LATIN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.'-]*[,.!?]?$")


def norm(w):
    w = str(w).replace("\u200c", "").replace("ي", "ی").replace("ى", "ی").replace("ك", "ک").replace("ة", "ه").replace("أ", "ا").replace("إ", "ا")
    w = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", w).translate(FA_DIGITS).lower()
    return re.sub(r"[^\w]", "", w)


def _sim(a, b, cache={}):  # noqa: B006 - tiny per-process memo
    if a == b:
        return 1.0 if a else 0.0
    if not a or not b:
        return 0.0
    k = (a, b)
    if k not in cache:
        if len(cache) > 200000:
            cache.clear()
        cache[k] = difflib.SequenceMatcher(None, a, b).ratio()
    return cache[k]


def align(script, heard):
    """script: [word], heard: [(word, s, e)] -> [(s, e) or None] per script word. Banded DP with 1:1, 1:2, 2:1 steps."""
    n, m = len(script), len(heard)
    if not n or not m:
        return [None] * n
    S, T = [norm(w) for w in script], [norm(h[0]) for h in heard]
    band = max(40, abs(n - m) + 30)
    INF = float("inf")
    D, B = {(0, 0): 0.0}, {}

    def relax(i, j, cost, frm, op):
        if cost < D.get((i, j), INF):
            D[(i, j)] = cost
            B[(i, j)] = (frm, op)

    for i in range(n + 1):
        mid = i * m / n
        for j in range(max(0, int(mid - band)), min(m, int(mid + band)) + 1):
            d = D.get((i, j))
            if d is None:
                continue
            if i < n:
                relax(i + 1, j, d + 0.9, (i, j), "s")             # script word nobody heard
            if j < m:
                relax(i, j + 1, d + 0.7, (i, j), "t")             # heard word not in the script
            if i < n and j < m:
                relax(i + 1, j + 1, d + (1 - _sim(S[i], T[j])) * 1.5, (i, j), "11")
            if i + 1 < n and j < m:     # a half-space split: "می کنم" heard as one word (and the reverse below)
                relax(i + 2, j + 1, d + (1 - _sim(S[i] + S[i + 1], T[j])) * 3 + 0.25, (i, j), "21")
            if i < n and j + 1 < m:
                relax(i + 1, j + 2, d + (1 - _sim(S[i], T[j] + T[j + 1])) * 3 + 0.25, (i, j), "12")
    out = [None] * n
    node = (n, m)
    if node not in B and node != (0, 0):          # band too narrow for a wildly different script: give up gracefully
        return out
    while node != (0, 0):
        (pi, pj), op = B[node]
        if op == "11" and _sim(S[pi], T[pj]) >= 0.34:
            out[pi] = (heard[pj][1], heard[pj][2])
        elif op == "21":
            s, e = heard[pj][1], heard[pj][2]
            a, b = max(1, len(S[pi])), max(1, len(S[pi + 1]))
            cut = s + (e - s) * a / (a + b)
            out[pi], out[pi + 1] = (s, cut), (cut, e)
        elif op == "12":
            out[pi] = (heard[pj][1], heard[pj + 1][2])
        node = (pi, pj)
    return out


def _fill(times, words, duration):
    """Interpolate missing (None) times between known neighbours, by word length."""
    n = len(times)
    i = 0
    while i < n:
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < n and times[j] is None:
            j += 1
        a = times[i - 1][1] if i else max(0.0, (times[j][0] if j < n else 0.0) - 0.35 * (j - i))
        b = times[j][0] if j < n else min(duration, a + 0.35 * (j - i)) if duration else a + 0.35 * (j - i)
        b = max(b, a + 0.05 * (j - i))
        lens = [max(1, len(norm(w))) for w in words[i:j]]
        tot, c = sum(lens), 0
        for k in range(i, j):
            s = a + (b - a) * c / tot
            c += lens[k - i]
            times[k] = (s, a + (b - a) * c / tot)
        i = j
    return times


def _clean(w):
    return MARK.sub("", str(w)).strip()


OPEN = (("**", "xl", "**"), ("*", "key", "*"), ("[", "box", "]"), ("_", "ul", "_"))
TAILP = re.compile(r"[.!?؟،,:;…»)\"']*$")


def script_tokens(script):
    """The typed text may carry the editor markup (*key* **xl** [box words] _ul_): [(word, level)], markup removed."""
    out, mode, close = [], "", ""
    for raw in str(script or "").replace("|", " ").split():
        w, k = raw, mode
        if not mode:
            for o, lvl, c in OPEN:
                if w.startswith(o) and len(w) > len(o):
                    mode, close, k, w = lvl, c, lvl, w[len(o):]
                    break
        if mode:
            tail = TAILP.search(w).group(0)
            body = w[:len(w) - len(tail)]
            if body.endswith(close):
                w, mode = body[:-len(close)] + tail, ""
        w = _clean(w)
        if w:
            out.append((w, k))
    return out


def _auto_key(words, levels):
    """No emphasis given: mark the most meaningful word of a block (longest non-stop word) as key."""
    if any(levels) or len(words) < 3:
        return levels
    best, bl = None, 3
    for i, w in enumerate(words):
        n = norm(w)
        if n not in STOP and len(n) > bl:
            best, bl = i, len(n)
    if best is not None:
        levels = list(levels)
        levels[best] = "key"
    return levels


def _markup(words, levels):
    out, i = [], 0
    while i < len(words):
        k = levels[i]
        j = i + 1
        while k in ("box", "key", "xl") and j < len(words) and levels[j] == k:
            j += 1
        span = " ".join(words[i:j])
        out.append({"box": f"[{span}]", "key": f"*{span}*", "xl": f"**{span}**", "ul": f"_{span}_"}.get(k, span))
        i = j
    return " ".join(out)


def build(heard, script="", duration=0.0, max_words=7, max_chars=34, max_dur=3.2, pause=0.55):
    rows = []
    for h in heard if isinstance(heard, list) else []:
        if not isinstance(h, dict):
            continue
        try:
            s, e = float(h.get("s")), float(h.get("e"))
        except (TypeError, ValueError):
            continue
        w = _clean(h.get("w", ""))
        if w and s == s and e == e and e >= s >= 0:
            rows.append((w, s, e, h.get("k") if h.get("k") in LEVELS else ""))
    rows.sort(key=lambda r: r[1])
    if not rows:
        raise ValueError("no timed words")
    typed = script_tokens(script)
    words = [w for w, _ in typed]
    if words:
        times = _fill(align(words, [(w, s, e) for w, s, e, _ in rows]), words, duration)
        lv_heard = {}
        for w, s, e, k in rows:
            if k:
                lv_heard[round(s, 2)] = k
        levels = [k or lv_heard.get(round(t[0], 2), "") for (_, k), t in zip(typed, times)]   # the user's own markup wins
    else:
        words, times, levels = [r[0] for r in rows], [(r[1], r[2]) for r in rows], [r[3] for r in rows]
    # blocks: break on pauses, sentence ends, size limits
    blocks, cur = [], []
    for i, w in enumerate(words):
        if cur:
            first, prev = cur[0], cur[-1]
            chars = sum(len(words[k]) + 1 for k in cur)
            gap = times[i][0] - times[prev][1]
            latin = LATIN.search(w) and LATIN.search(words[prev]) and not END.search(words[prev])
            phrase = latin or (levels[i] and levels[i] == levels[prev] and levels[i] != "ul" and not END.search(words[prev]))
            if phrase and gap < pause * 2 and len(cur) < max_words + 3:
                cur.append(i)        # never split a marked phrase ("*کادر درمانم*") across two blocks
                continue
            if (gap >= pause or len(cur) >= max_words or chars + len(w) > max_chars
                    or times[i][1] - times[first][0] > max_dur or (END.search(words[prev]) and len(cur) >= 2)
                    or (SOFT.search(words[prev]) and len(cur) >= 4)):
                blocks.append(cur)
                cur = []
        cur.append(i)
    if cur:
        blocks.append(cur)
    for bi in range(len(blocks) - 1, 0, -1):      # never leave one word alone when it can join the block before it
        b, a = blocks[bi], blocks[bi - 1]
        if len(b) == 1 and len(a) < max_words + 2 and times[b[0]][0] - times[a[-1]][1] < pause:
            a.extend(b)
            del blocks[bi]
    subs = []
    auto = not any(levels)        # the user or Hermes chose the emphasis: do not add our own
    for bi, b in enumerate(blocks):
        ws = [words[k] for k in b]
        lv = _auto_key(ws, [levels[k] for k in b]) if auto else [levels[k] for k in b]
        s = max(0.0, times[b[0]][0] - 0.05)
        if subs:
            s = max(s, float(subs[-1]["e"]))
        last_end = times[b[-1]][1]
        nxt = times[blocks[bi + 1][0]][0] - 0.02 if bi + 1 < len(blocks) else float(duration or last_end + 0.6)
        e = max(s + 0.4, min(last_end + 0.4, nxt))
        subs.append({"s": round(s, 2), "e": round(e, 2), "t": _markup(ws, lv), "w": [[round(times[k][0], 2), round(times[k][1], 2)] for k in b]})
    return subs


if __name__ == "__main__":   # quick self-check: python core/subsync.py
    heard = [{"w": w, "s": i * 0.4, "e": i * 0.4 + 0.35} for i, w in enumerate("سلام من یکی از اعضای کادر درمانم و دوست دارم".split())]
    out = build(heard, "سلام! من یکی از اعضای کادر درمانم و دوست دارم خارج از کشور کار کنم.", 8)
    assert out[0]["t"].startswith("سلام!"), out
    allw = [w for x in out for w in x["w"]]
    assert allw[7] == [2.8, 3.15] and allw[9] == [3.6, 3.95], allw     # "و" and "دارم" keep the heard times
    assert sum(len(x["w"]) for x in out) == 15, out
    assert all(len(x["w"]) > 1 for x in out), out                      # no orphan last word
    assert all(x["w"][i][0] <= x["w"][i + 1][0] for x in out for i in range(len(x["w"]) - 1)), out
    marked = build(heard, "سلام! من یکی از اعضای [کادر درمانم] و دوست دارم", 8)
    assert "[کادر درمانم]" in marked[0]["t"], marked
    print("ok", out)
