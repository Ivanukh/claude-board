# Налаштування Wi-Fi з самого пристрою: пошук мереж, вибір джойстиком,
# екранна клавіатура для пароля. Відомі мережі зберігаються у wifi.json на Pico.
import json
import time

from ui import W, H, BG, PANEL, FG, DIM, FAINT, ACCENT, GREEN, YELLOW, RED, text, ctext, rtext

KNOWN_FILE = "wifi.json"

PAGES = (
    ("1234567890", "qwertyuiop", "asdfghjkl-", "zxcvbnm_.@"),
    ("1234567890", "QWERTYUIOP", "ASDFGHJKL-", "ZXCVBNM_.@"),
    ("!\"#$%&'()*", "+,-./:;<=>", "?@[\\]^_`{|", "}~        "),
)
SPECIAL = ("aA", "#+", "spc", "del", "OK")   # нижній ряд
COLS, ROWS = 10, 5


# ------------------------------------------------------------ відомі мережі
def load_known():
    try:
        with open(KNOWN_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def save_known(d):
    with open(KNOWN_FILE, "w") as f:
        json.dump(d, f)


def ssid_str(b):
    try:
        s = b.decode()
    except Exception:
        s = str(b)
    return s


def printable(s):
    return "".join(c if 32 <= ord(c) < 127 else "?" for c in s)


# ------------------------------------------------------------------ малювання
def _title(fb, t):
    fb.fill_rect(0, 0, W, 24, PANEL)
    text(fb, t, 6, 4, ACCENT, 2)


def _signal(fb, x, y, rssi):
    lvl = 4 if rssi > -55 else 3 if rssi > -65 else 2 if rssi > -75 else 1
    for i in range(4):
        h = 3 + i * 3
        fb.fill_rect(x + i * 5, y + 12 - h, 3, h, GREEN if i < lvl else FAINT)


def draw_list(fb, nets, sel, top, known, msg=""):
    fb.fill(BG)
    _title(fb, "WI-FI")
    rtext(fb, "%d found" % len(nets), W - 6, 8, DIM)
    if not nets:
        ctext(fb, msg or "No networks", 100, DIM, 2)
        ctext(fb, "B: scan again", 130, FAINT)
    rows = 6
    for i, n in enumerate(nets[top:top + rows]):
        idx = top + i
        y = 30 + i * 30
        if idx == sel:
            fb.fill_rect(0, y - 2, W, 28, PANEL)
            fb.fill_rect(0, y - 2, 3, 28, ACCENT)
        name = printable(n[0])
        text(fb, name[:12], 8, y + 1, FG, 2)
        info = ("lock" if n[2] else "open") + (" saved" if n[0] in known else "")
        text(fb, info, 8, y + 19, YELLOW if n[0] in known else DIM)
        _signal(fb, W - 26, y + 4, n[1])
    if msg and nets:
        fb.fill_rect(0, H - 34, W, 12, PANEL)
        ctext(fb, msg[:29], H - 32, YELLOW)
    text(fb, "A:select B:scan X:exit", 4, H - 14, FAINT)


def draw_keyboard(fb, ssid, pwd, page, r, c, show, msg=""):
    fb.fill(BG)
    _title(fb, "PASSWORD")
    text(fb, printable(ssid)[:29], 6, 30, DIM)
    # поле вводу
    fb.fill_rect(4, 42, W - 8, 22, PANEL)
    vis = pwd if show else "*" * len(pwd)
    vis = vis[-13:]
    text(fb, vis, 8, 45, FG, 2)
    cx = 8 + len(vis) * 16
    blink = getattr(time, "ticks_ms", lambda: 0)() // 500 % 2 == 0
    if cx < W - 8 and blink:
        fb.fill_rect(cx, 45, 2, 16, ACCENT)
    rtext(fb, "%d" % len(pwd), W - 6, 68, FAINT)
    # клавіші
    kw, kh, x0, y0 = 23, 26, 5, 82
    keys = PAGES[page]
    for rr in range(4):
        for cc in range(COLS):
            ch = keys[rr][cc]
            x, y = x0 + cc * kw, y0 + rr * kh
            on = (rr == r and cc == c)
            fb.fill_rect(x, y, kw - 2, kh - 2, ACCENT if on else PANEL)
            if ch != " ":
                text(fb, ch, x + 3, y + 5, BG if on else FG, 2)
    # спеціальний ряд: 5 клавіш по 2 колонки
    y = y0 + 4 * kh
    for i, lab in enumerate(SPECIAL):
        x = x0 + i * 2 * kw
        on = (r == 4 and c // 2 == i)
        col = ACCENT if on else (GREEN if lab == "OK" else PANEL)
        fb.fill_rect(x, y, 2 * kw - 2, kh - 2, col)
        lab = {"aA": "ABC" if page == 0 else "abc"}.get(lab, lab)
        text(fb, lab, x + (2 * kw - 2 - len(lab) * 8) // 2, y + 8, BG if (on or col == GREEN) else FG)
    if msg:
        fb.fill_rect(0, H - 32, W, 12, RED)
        ctext(fb, msg[:29], H - 30, FG)
    text(fb, "A:key B:del Y:show X:back", 4, H - 14, FAINT)


def draw_msg(fb, title, lines, color=DIM):
    fb.fill(BG)
    _title(fb, title)
    for i, l in enumerate(lines):
        ctext(fb, l[:29], 90 + i * 16, color if i else FG)


# -------------------------------------------------------------------- логіка
def scan(wlan):
    wlan.active(True)
    best = {}
    for r in wlan.scan():
        s = ssid_str(r[0])
        if not s:
            continue
        if s not in best or r[3] > best[s][1]:
            best[s] = (s, r[3], r[4] != 0)
    return sorted(best.values(), key=lambda n: -n[1])


def connect(wlan, lcd, ssid, pwd, timeout=20):
    wlan.active(True)
    try:
        wlan.disconnect()
    except Exception:
        pass
    if pwd:
        wlan.connect(ssid, pwd)
    else:
        wlan.connect(ssid)
    for i in range(timeout):
        if wlan.isconnected():
            return True
        st = wlan.status()
        if st < 0 and i > 2:  # помилка: неправильний пароль, мережу не знайдено тощо
            break
        if lcd:
            draw_msg(lcd, "WI-FI", [printable(ssid)[:29], "connecting %ds" % i])
            lcd.show()
        time.sleep(1)
    return wlan.isconnected()


def auto_connect(wlan, lcd, known):
    """Пробує відомі мережі, які зараз видно. True — підключено."""
    if wlan.isconnected():
        return True
    if not known:
        return False
    try:
        nets = scan(wlan)
    except Exception:
        return False
    for s, rssi, _ in nets:
        if s in known and connect(wlan, lcd, s, known[s], 15):
            return True
    return False


def keyboard(lcd, buttons, ssid):
    """Повертає введений пароль або None, якщо натиснули X."""
    pwd, page, r, c, show = "", 0, 1, 0, False
    buttons.clear()
    last = 0
    while True:
        b = buttons.pressed()
        for k in b:
            if k == "UP":
                r = (r - 1) % ROWS
            elif k == "DOWN":
                r = (r + 1) % ROWS
            elif k == "LEFT":
                c = (c - (2 if r == 4 else 1)) % COLS
            elif k == "RIGHT":
                c = (c + (2 if r == 4 else 1)) % COLS
            elif k == "B":
                pwd = pwd[:-1]
            elif k == "Y":
                show = not show
            elif k == "X":
                return None
            elif k in ("A", "CTRL"):
                if r < 4:
                    ch = PAGES[page][r][c]
                    if ch != " " and len(pwd) < 63:
                        pwd += ch
                else:
                    lab = SPECIAL[c // 2]
                    if lab == "aA":
                        page = 0 if page else 1
                    elif lab == "#+":
                        page = 2 if page != 2 else 0
                    elif lab == "spc" and len(pwd) < 63:
                        pwd += " "
                    elif lab == "del":
                        pwd = pwd[:-1]
                    elif lab == "OK":
                        return pwd
        now = time.ticks_ms()
        if b or time.ticks_diff(now, last) > 500:
            draw_keyboard(lcd, ssid, pwd, page, r, c, show)
            lcd.show()
            last = now
        time.sleep_ms(15)


def run(lcd, wlan, buttons):
    """Інтерактивне налаштування. Повертає True, коли підключено; False, якщо вийшли через X."""
    known = load_known()
    nets, sel, top, msg = [], 0, 0, ""

    def rescan():
        draw_msg(lcd, "WI-FI", ["Scanning..."])
        lcd.show()
        try:
            return scan(wlan)
        except Exception:
            return []

    nets = rescan()
    buttons.clear()
    last_draw = 0
    while True:
        b = buttons.pressed()
        for k in b:
            if k == "UP" and nets:
                sel = (sel - 1) % len(nets)
            elif k == "DOWN" and nets:
                sel = (sel + 1) % len(nets)
            elif k == "B":
                nets, sel, msg = rescan(), 0, ""
            elif k == "X":
                return wlan.isconnected()
            elif k in ("A", "CTRL") and nets:
                ssid, _, locked = nets[sel]
                pwd = ""
                if locked:
                    pwd = known.get(ssid)
                    if pwd is None:
                        pwd = keyboard(lcd, buttons, ssid)
                    if pwd is None:
                        buttons.clear()
                        continue
                if connect(wlan, lcd, ssid, pwd):
                    known[ssid] = pwd
                    save_known(known)
                    draw_msg(lcd, "WI-FI", ["Connected!", printable(ssid)[:29],
                                            wlan.ifconfig()[0]], GREEN)
                    lcd.show()
                    time.sleep(2)
                    return True
                known.pop(ssid, None)   # збережений пароль не підійшов — забуваємо
                save_known(known)
                msg = "wrong password or no signal"
                buttons.clear()
        if sel < top:
            top = sel
        elif sel >= top + 6:
            top = sel - 5
        now = time.ticks_ms()
        if b or time.ticks_diff(now, last_draw) > 1000:
            draw_list(lcd, nets, sel, top, known, msg)
            lcd.show()
            last_draw = now
        time.sleep_ms(15)
