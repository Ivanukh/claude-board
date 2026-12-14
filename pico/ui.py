# Малювання екранів Claude Board. Лише framebuf, без заліза — тому ці ж функції
# можна запускати на компʼютері для прев'ю (tools/preview.py).
import framebuf

W = 240
H = 240


def rgb(r, g, b):
    # ST7789 чекає старший байт першим, а framebuf пише молодший — міняємо місцями.
    c = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
    return ((c & 0xFF) << 8) | (c >> 8)


BG = rgb(12, 12, 16)
PANEL = rgb(32, 32, 40)
FG = rgb(235, 235, 240)
DIM = rgb(140, 140, 150)
FAINT = rgb(70, 70, 80)
ACCENT = rgb(217, 119, 87)     # теракотовий
GREEN = rgb(80, 200, 120)
YELLOW = rgb(240, 190, 60)
RED = rgb(235, 80, 70)
BLUE = rgb(90, 150, 240)

SCREENS = ("LIMITS", "USAGE 24H", "TOKENS 24H", "TOKENS 7D", "SESSIONS", "CLOCK")

_mono = {}


def text(fb, s, x, y, c, scale=1):
    s = str(s)
    if scale == 1:
        fb.text(s, x, y, c)
        return
    n = len(s)
    if not n:
        return
    buf = _mono.get(n)
    if buf is None:
        buf = framebuf.FrameBuffer(bytearray(n * 8), n * 8, 8, framebuf.MONO_HLSB)
        _mono[n] = buf
    buf.fill(0)
    buf.text(s, 0, 0, 1)
    fr = fb.fill_rect
    px = buf.pixel
    for yy in range(8):
        run = -1
        for xx in range(n * 8 + 1):
            on = xx < n * 8 and px(xx, yy)
            if on and run < 0:
                run = xx
            elif not on and run >= 0:
                fr(x + run * scale, y + yy * scale, (xx - run) * scale, scale, c)
                run = -1


def text_w(s, scale=1):
    return len(str(s)) * 8 * scale


def ctext(fb, s, y, c, scale=1):
    text(fb, s, (W - text_w(s, scale)) // 2, y, c, scale)


def rtext(fb, s, xr, y, c, scale=1):
    text(fb, s, xr - text_w(s, scale), y, c, scale)


def level_color(p):
    if p is None:
        return DIM
    if p >= 80:
        return RED
    if p >= 50:
        return YELLOW
    return GREEN


def fmt_tok(n):
    n = n or 0
    if n >= 10000000:
        return "%dM" % (n // 1000000)
    if n >= 1000000:
        return "%.1fM" % (n / 1000000)
    if n >= 10000:
        return "%dk" % (n // 1000)
    if n >= 1000:
        return "%.1fk" % (n / 1000)
    return str(n)


def fmt_dur(s):
    s = max(0, int(s))
    if s >= 86400:
        return "%dd%dh" % (s // 86400, (s % 86400) // 3600)
    if s >= 3600:
        return "%dh%02dm" % (s // 3600, (s % 3600) // 60)
    if s >= 60:
        return "%dm" % (s // 60)
    return "%ds" % s


def bar(fb, x, y, w, h, p, c):
    fb.fill_rect(x, y, w, h, PANEL)
    if p:
        fw = int(w * min(100, max(0, p)) / 100)
        fb.fill_rect(x, y, fw, h, c)
    for q in (25, 50, 75):  # поділки
        fb.vline(x + w * q // 100, y, h, BG)


def header(fb, st):
    p = st.get("data") or {}
    lim = p.get("lim") or {}
    p5 = (lim.get("5h") or {}).get("p")
    hb = RED if (p5 is not None and p5 >= 90) else PANEL
    fb.fill_rect(0, 0, W, 24, hb)
    text(fb, SCREENS[st["screen"]], 6, 4, FG if hb == RED else ACCENT, 2)
    clock = p.get("time", "--:--")
    rtext(fb, clock, W - 16, 8, FG)
    fb.fill_rect(W - 10, 9, 6, 6, GREEN if st.get("link") else RED)
    # точки сторінок
    n = len(SCREENS)
    x0 = (W - (n * 10 - 4)) // 2
    for i in range(n):
        if i == st["screen"]:
            fb.fill_rect(x0 + i * 10, H - 7, 6, 4, ACCENT)
        else:
            fb.fill_rect(x0 + i * 10 + 1, H - 6, 4, 2, FAINT)


def footer(fb, s, c=DIM):
    text(fb, s[:29], 4, H - 20, c)


# --------------------------------------------------------------------- екрани
def scr_limits(fb, p, el):
    lim = p.get("lim") or {}
    y = 30
    for key, label in (("5h", "5-HOUR SESSION"), ("7d", "WEEKLY (7 DAYS)")):
        w = lim.get(key)
        text(fb, label, 8, y, DIM)
        if not w:
            text(fb, "no data", 8, y + 16, FAINT, 2)
            y += 74
            continue
        pc = w["p"]
        col = level_color(pc)
        text(fb, "%d%%" % int(pc + 0.5), 8, y + 12, col, 4)
        left = w.get("r")
        if left is not None:
            left = left - el
            rtext(fb, "resets in", 232, y + 14, DIM)
            rtext(fb, fmt_dur(left) if left > 0 else "now", 232, y + 26, FG, 2)
        bar(fb, 8, y + 50, 224, 12, pc, col)
        y += 74
    # додаткові вікна
    for key, label in (("7d_sonnet", "Sonnet 7d"), ("7d_opus", "Opus 7d")):
        w = lim.get(key)
        if w and y < 196:
            text(fb, label, 8, y, DIM)
            rtext(fb, "%d%%" % int(w["p"] + 0.5), 232, y, FG)
            bar(fb, 88, y + 1, 100, 6, w["p"], level_color(w["p"]))
            y += 14
    ex = lim.get("extra")
    if ex and y < 196 and ex.get("used") is not None:
        text(fb, "Extra $%s/%s" % (ex.get("used"), ex.get("limit")), 8, y, DIM)
    err = p.get("err")
    if err:
        footer(fb, err, RED)
    elif p.get("src") == "none":
        footer(fb, "no limits yet: run claude", YELLOW)
    else:
        footer(fb, "%s, %s ago" % (p.get("src", "?"), fmt_dur(p.get("age", 0) + el)))


def scr_usage24(fb, p, el):
    pts = p.get("u24") or []
    x0, y0, cw, ch = 30, 34, 202, 150
    yb = y0 + ch
    for q in (0, 50, 80, 100):
        yy = yb - ch * q // 100
        for xx in range(x0, x0 + cw, 4):
            fb.pixel(xx, yy, FAINT if q != 80 else rgb(110, 50, 45))
        rtext(fb, str(q), x0 - 4, yy - 3, DIM)
    n = len(pts)
    if n:
        bw = cw / n
        for i, v in enumerate(pts):
            if v is None or v < 0:
                continue
            h = max(1, ch * min(v, 100) // 100)
            fb.fill_rect(x0 + int(i * bw), yb - h, max(1, int(bw) - 1), h, level_color(v))
    text(fb, "-24h", x0, yb + 6, DIM)
    ctext(fb, "-12h", yb + 6, DIM)
    rtext(fb, "now", x0 + cw, yb + 6, DIM)
    valid = [v for v in pts if v is not None and v >= 0]
    if valid:
        footer(fb, "5h limit %%  peak %d%%" % max(valid))
    else:
        footer(fb, "history builds over time", DIM)


def _bars(fb, vals, x0, y0, cw, ch, gap, col):
    n = len(vals)
    if not n:
        return 0
    mx = max(max(vals), 1)
    bw = (cw - gap * (n - 1)) // n
    for i, v in enumerate(vals):
        h = ch * v // mx
        x = x0 + i * (bw + gap)
        fb.fill_rect(x, y0 + ch - 1, bw, 1, FAINT)
        if h:
            fb.fill_rect(x, y0 + ch - h, bw, h, col)
    return bw


def scr_tok24(fb, p, el):
    vals = p.get("h") or []
    x0, y0, cw, ch = 8, 44, 224, 140
    mx = max(vals) if vals else 0
    text(fb, "max/h " + fmt_tok(mx), 8, 30, DIM)
    bw = _bars(fb, vals, x0, y0, cw, ch, 2, ACCENT)
    h0 = p.get("h0", 0)
    for i in range(0, len(vals), 6):
        text(fb, "%02d" % ((h0 + i) % 24), x0 + i * (bw + 2), y0 + ch + 4, DIM)
    t = p.get("today") or {}
    footer(fb, "today %s tok %d msg" % (fmt_tok(t.get("tok")), t.get("msgs", 0)))


def scr_tok7(fb, p, el):
    vals = p.get("d") or []
    labels = p.get("dl") or []
    x0, y0, cw, ch = 8, 44, 224, 136
    bw = _bars(fb, vals, x0, y0, cw, ch, 8, BLUE)
    mx = max(vals) if vals else 0
    for i, v in enumerate(vals):
        x = x0 + i * (bw + 8)
        s = fmt_tok(v)
        h = ch * v // max(mx, 1)
        text(fb, s, x + (bw - text_w(s)) // 2, y0 + ch - h - 10, FG)
        if i < len(labels):
            lb = labels[i]
            text(fb, lb, x + (bw - text_w(lb)) // 2, y0 + ch + 4,
                 ACCENT if i == len(vals) - 1 else DIM)
    footer(fb, "7 days total %s tok" % fmt_tok(sum(vals)))


def scr_sessions(fb, p, el, scroll):
    ss = p.get("s") or []
    if not ss:
        ctext(fb, "No active", 90, DIM, 2)
        ctext(fb, "sessions", 110, DIM, 2)
        ctext(fb, "(last 30 min)", 134, FAINT)
        return 0
    rows = 6
    scroll = max(0, min(scroll, len(ss) - rows)) if len(ss) > rows else 0
    y = 30
    for s in ss[scroll:scroll + rows]:
        st = s.get("st")
        col = {"work": GREEN, "wait": YELLOW}.get(st, FAINT)
        if st == "work" and (el // 1) % 2:  # мигає, коли працює
            col = rgb(40, 110, 60)
        fb.fill_rect(8, y + 4, 8, 8, col)
        text(fb, (s.get("n") or "?")[:13], 22, y, FG, 2)
        info = s.get("m") or ""
        if s.get("c") is not None:
            info += " ctx%d%%" % int(s["c"])
        info += " " + {"work": "work", "wait": "wait"}.get(st, "idle")
        text(fb, info[:20], 22, y + 18, DIM)
        rtext(fb, fmt_dur(s.get("a", 0) + el), 232, y + 18, DIM)
        y += 32
    if len(ss) > rows:
        footer(fb, "%d-%d of %d  (up/down)" % (scroll + 1, scroll + rows, len(ss)))
    return scroll


def scr_clock(fb, p, el, st):
    t = p.get("time", "--:--")
    ctext(fb, t, 40, FG, 6)
    lim = p.get("lim") or {}
    y = 110
    for key, label in (("5h", "5h"), ("7d", "7d")):
        w = lim.get(key)
        if w:
            text(fb, label, 8, y + 2, DIM)
            bar(fb, 32, y, 150, 12, w["p"], level_color(w["p"]))
            rtext(fb, "%d%%" % int(w["p"] + 0.5), 232, y + 2, FG)
        y += 22
    t = p.get("today") or {}
    text(fb, "today  %s tok" % fmt_tok(t.get("tok")), 8, y + 8, DIM)
    text(fb, "output %s tok" % fmt_tok(t.get("out")), 8, y + 20, DIM)
    footer(fb, ("server " + st.get("server", "?"))[:29], FAINT)


def draw(fb, st):
    fb.fill(BG)
    p = st.get("data")
    el = st.get("elapsed", 0)
    header(fb, st)
    if not p:
        ctext(fb, "Waiting for", 90, DIM, 2)
        ctext(fb, "server...", 112, DIM, 2)
        for i, line in enumerate(st.get("status", [])[:4]):
            ctext(fb, line[:29], 150 + i * 12, FAINT)
        return
    s = st["screen"]
    if s == 0:
        scr_limits(fb, p, el)
    elif s == 1:
        scr_usage24(fb, p, el)
    elif s == 2:
        scr_tok24(fb, p, el)
    elif s == 3:
        scr_tok7(fb, p, el)
    elif s == 4:
        st["scroll"] = scr_sessions(fb, p, el, st.get("scroll", 0))
    else:
        scr_clock(fb, p, el, st)
    if not st.get("link"):
        fb.fill_rect(0, H - 34, W, 12, RED)
        ctext(fb, "offline: data is old", H - 32, FG)
