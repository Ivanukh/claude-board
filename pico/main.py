# Claude Board: автономна прошивка для Raspberry Pi Pico W + Waveshare Pico-LCD-1.3 (MicroPython).
# Pico сам підключається до Wi-Fi, синхронізує час і раз на кілька хвилин питає в Anthropic ліміти.
# Джойстик вліво/вправо (або натиск): інший екран; A: яскравість; B: автоперегортання;
# X: на екран LIMITS; Y: перевірити ліміти зараз; утримати центр джойстика: налаштування Wi-Fi.
import gc
import json
import time

import network

import buttons
import config
import ui
import wifi_setup
from lcd import LCD

lcd = LCD()   # великий буфер кадру виділяємо першим, поки памʼять не фрагментована
gc.collect()

import claude_api  # noqa: E402

HIST_FILE = "hist.json"
st = {"screen": 0, "scroll": 0, "data": None, "link": False, "elapsed": 0, "status": []}

def status(*lines):
    st["status"] = list(lines)
    ui.draw(lcd, st)
    lcd.show()


# --------------------------------------------------------------------- час
def utc_offset(t):
    off = config.TZ_HOURS * 3600
    if not config.EU_DST:
        return off
    y = time.gmtime(t)[0]

    def last_sunday(month):
        # останній день місяця, потім назад до неділі (weekday: 0=Пн .. 6=Нд)
        nxt = time.mktime((y + (month == 12), month % 12 + 1, 1, 1, 0, 0, 0, 0))
        d = nxt - 86400
        while time.gmtime(d)[6] != 6:
            d -= 86400
        return d  # 01:00 UTC

    if last_sunday(3) <= t < last_sunday(10):
        off += 3600
    return off


def local(t=None):
    t = time.time() if t is None else t
    return time.gmtime(t + utc_offset(t))


def sync_time():
    import ntptime
    for host in ("pool.ntp.org", "time.google.com"):
        try:
            ntptime.host = host
            ntptime.settime()
            return True
        except Exception:
            time.sleep(1)
    return False


# ------------------------------------------------------------------ мережа
wlan = network.WLAN(network.STA_IF)


def known_networks():
    known = wifi_setup.load_known()
    ssid = getattr(config, "WIFI_SSID", "")
    if ssid and ssid not in known:
        known[ssid] = getattr(config, "WIFI_PASSWORD", "")
    return known


def wifi_connect(interactive=True):
    """Підключається до відомої мережі; якщо не вдалось і interactive — відкриває налаштування."""
    if wlan.isconnected():
        return True
    wlan.active(True)
    try:
        wlan.config(pm=0xa11140)  # без енергозбереження: стабільніше зʼєднання
    except Exception:
        pass
    status("Wi-Fi: searching...")
    if wifi_setup.auto_connect(wlan, lcd, known_networks()):
        return True
    while interactive:
        if wifi_setup.run(lcd, wlan, buttons):
            buttons.clear()
            return True
    return False


# ---------------------------------------------------------------- історія
def hist_load():
    try:
        with open(HIST_FILE) as f:
            return json.load(f)
    except Exception:
        return []


def hist_save(h):
    try:
        with open(HIST_FILE, "w") as f:
            json.dump(h, f)
    except Exception:
        pass


def hist_series(h, now, hours=24, points=48):
    step = hours * 3600 // points
    start = now - hours * 3600
    out = [-1] * points
    for t, p in h:
        i = int((t - start) // step)
        if 0 <= i < points:
            out[i] = int(p + 0.5)
    return out


# ------------------------------------------------------------- головний цикл
def main():
    bright = [15, 35, 60, 100]
    bi = min(range(4), key=lambda i: abs(bright[i] - config.BRIGHTNESS))
    lcd.backlight(bright[bi])
    auto = config.AUTO_ROTATE_SECONDS
    rotate_on = auto > 0
    poll_s = max(5, config.POLL_MINUTES) * 60

    if not config.CLAUDE_TOKEN:
        status("no CLAUDE_TOKEN", "in config.py", "run: claude setup-token")
        while True:
            time.sleep(1)

    status("starting...")
    wifi_connect()
    status("syncing time...")
    time_ok = sync_time()

    hist = hist_load()
    limits, src, err = None, "", ""
    fetched_at = 0          # time.time() останньої вдалої перевірки
    next_poll = 0           # time.time() наступної перевірки
    last_try = 0
    last_draw = 0
    last_rot = time.ticks_ms()
    wifi_lost = 0

    while True:
        now_ms = time.ticks_ms()
        now = time.time()
        dirty = False

        for b in buttons.pressed():
            dirty = True
            n = len(ui.SCREENS)
            if b in ("RIGHT", "CTRL"):
                st["screen"] = (st["screen"] + 1) % n
            elif b == "LEFT":
                st["screen"] = (st["screen"] - 1) % n
            elif b == "A":
                bi = (bi + 1) % len(bright)
                lcd.backlight(bright[bi])
            elif b == "B":
                rotate_on = not rotate_on
                auto = auto or 10
            elif b == "X":
                st["screen"] = 0
            elif b == "Y" and now - last_try > 60:
                next_poll = 0
            elif b == "CTRL_LONG":   # утримати центр джойстика 1.5 с — налаштування Wi-Fi
                wifi_setup.run(lcd, wlan, buttons)
                buttons.clear()
                if not wlan.isconnected():
                    wifi_connect()
                if not time_ok:
                    time_ok = sync_time()
            last_rot = now_ms

        if rotate_on and time.ticks_diff(now_ms, last_rot) > auto * 1000:
            st["screen"] = (st["screen"] + 1) % len(ui.SCREENS)
            last_rot = now_ms
            dirty = True

        if not wlan.isconnected():
            st["link"] = False
            wifi_lost += 1
            # кілька спроб тихо перепідключитись, потім — екран вибору мережі
            if not wifi_connect(interactive=wifi_lost >= 3):
                status("Wi-Fi lost", "retrying...")
                time.sleep(10)
            else:
                wifi_lost = 0
            continue
        if not time_ok:
            time_ok = sync_time()

        if now >= next_poll:
            last_try = now
            if st["data"] is None:
                status("checking limits...")
            gc.collect()
            try:
                lim, s, e = claude_api.fetch_limits(config.CLAUDE_TOKEN, config.MODEL)
            except Exception as ex:
                lim, s, e = None, "", "net: %r" % ex
            gc.collect()
            if lim:
                limits, src, err = lim, s, ""
                fetched_at = time.time()
                next_poll = fetched_at + poll_s
                if "5h" in lim:
                    hist.append([int(fetched_at), round(lim["5h"]["p"], 1)])
                    hist = [r for r in hist if r[0] > fetched_at - 86400]
                    hist_save(hist)
            else:
                err = e[:60]
                next_poll = time.time() + (poll_s if e.startswith("http 4") else 120)
            dirty = True

        if dirty or time.ticks_diff(now_ms, last_draw) > 1000:
            now = time.time()
            lt = local(now)
            lim_view = {}
            for k, w in (limits or {}).items():
                left = (w["reset"] - now) if w.get("reset") else None
                p = w["p"]
                if left is not None and left <= 0:
                    p, left = 0.0, 0   # вікно вже скинулось
                lim_view[k] = {"p": p, "r": left}
            st["data"] = {
                "time": "%02d:%02d" % (lt[3], lt[4]) if time_ok else "--:--",
                "lim": lim_view,
                "src": src,
                "age": int(now - fetched_at) if fetched_at else None,
                "err": err,
                "u24": hist_series(hist, now),
            }
            st["link"] = bool(fetched_at) and now - fetched_at < poll_s * 2.5
            st["next_in"] = max(0, int(next_poll - now))
            st["ip"] = wlan.ifconfig()[0]
            st["status"] = [err] if err else []
            ui.draw(lcd, st)
            lcd.show()
            last_draw = now_ms
        time.sleep_ms(20)


try:
    main()
except Exception as e:
    import sys
    sys.print_exception(e)
    lcd.fill(ui.BG)
    ui.text(lcd, "ERROR", 8, 8, ui.RED, 2)
    msg = repr(e)
    for i in range(0, min(len(msg), 29 * 12), 29):
        ui.text(lcd, msg[i:i + 29], 4, 40 + i // 29 * 12, ui.FG)
    lcd.show()
