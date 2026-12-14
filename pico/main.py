# Claude Board — прошивка для Raspberry Pi Pico W + Waveshare Pico-LCD-1.3 (MicroPython).
# Джойстик вліво/вправо (або натиск) — інший екран; вгору/вниз — прокрутка сесій;
# A — яскравість; B — автоперегортання екранів; Y — оновити дані зараз; X — назад на "LIMITS".
import json
import socket
import time

import network
from machine import Pin

import config
import ui
from lcd import LCD

BEACON_PORT = 47800

lcd = LCD()
st = {"screen": 0, "scroll": 0, "data": None, "link": False, "elapsed": 0,
      "status": [], "server": config.SERVER or ""}

BTN = {name: Pin(n, Pin.IN, Pin.PULL_UP) for name, n in (
    ("A", 15), ("B", 17), ("X", 19), ("Y", 21),
    ("UP", 2), ("DOWN", 18), ("LEFT", 16), ("RIGHT", 20), ("CTRL", 3))}
_prev = {k: 1 for k in BTN}


def pressed():
    """Повертає список кнопок, натиснутих з моменту минулого виклику (активний рівень — 0)."""
    out = []
    for k, p in BTN.items():
        v = p.value()
        if v == 0 and _prev[k] == 1:
            out.append(k)
        _prev[k] = v
    return out


def status(*lines):
    st["status"] = list(lines)
    ui.draw(lcd, st)
    lcd.show()


# ------------------------------------------------------------------ мережа
wlan = network.WLAN(network.STA_IF)


def wifi_connect():
    if wlan.isconnected():
        return True
    wlan.active(True)
    try:
        wlan.config(pm=0xa11140)  # вимкнути енергозбереження — стабільніше зʼєднання
    except Exception:
        pass
    wlan.connect(config.WIFI_SSID, config.WIFI_PASSWORD)
    for i in range(30):
        if wlan.isconnected():
            return True
        status("Wi-Fi: " + config.WIFI_SSID, "connecting %ds" % i)
        time.sleep(1)
    status("Wi-Fi failed", "check config.py", "status %d" % wlan.status())
    return False


beacon_sock = None


def beacon_open():
    global beacon_sock
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("0.0.0.0", BEACON_PORT))
        s.setblocking(False)
        beacon_sock = s
    except OSError:
        beacon_sock = None


def beacon_check():
    """Читає UDP-маячок сервера: 'CLAUDEBOARD <port>'."""
    if config.SERVER or beacon_sock is None:
        return
    try:
        msg, addr = beacon_sock.recvfrom(64)
    except OSError:
        return
    parts = msg.decode().split()
    if len(parts) == 2 and parts[0] == "CLAUDEBOARD":
        st["server"] = "%s:%s" % (addr[0], parts[1])


def http_get(path):
    host, _, port = st["server"].partition(":")
    port = int(port or 8765)
    ai = socket.getaddrinfo(host, port)[0][-1]
    s = socket.socket()
    s.settimeout(4)
    try:
        s.connect(ai)
        s.send(("GET %s HTTP/1.0\r\nHost: %s\r\n\r\n" % (path, host)).encode())
        chunks = []
        while True:
            b = s.recv(1024)
            if not b:
                break
            chunks.append(b)
    finally:
        s.close()
    raw = b"".join(chunks)
    head, _, body = raw.partition(b"\r\n\r\n")
    if b" 200 " not in head.split(b"\r\n")[0]:
        raise OSError("http")
    return json.loads(body)


# ------------------------------------------------------------- головний цикл
def main():
    bright = [15, 35, 60, 100]
    bi = min(range(4), key=lambda i: abs(bright[i] - config.BRIGHTNESS))
    lcd.backlight(bright[bi])
    auto = config.AUTO_ROTATE_SECONDS
    rotate_on = auto > 0
    status("starting...")
    wifi_connect()
    beacon_open()

    recv_at = time.ticks_ms()
    last_poll = time.ticks_add(time.ticks_ms(), -100000)
    last_draw = 0
    last_rot = time.ticks_ms()
    fails = 0
    want_refresh = False

    while True:
        now = time.ticks_ms()
        dirty = False

        for b in pressed():
            dirty = True
            n = len(ui.SCREENS)
            if b in ("RIGHT", "CTRL"):
                st["screen"] = (st["screen"] + 1) % n
                st["scroll"] = 0
            elif b == "LEFT":
                st["screen"] = (st["screen"] - 1) % n
                st["scroll"] = 0
            elif b == "UP":
                st["scroll"] = max(0, st["scroll"] - 1)
            elif b == "DOWN":
                st["scroll"] += 1
            elif b == "A":
                bi = (bi + 1) % len(bright)
                lcd.backlight(bright[bi])
            elif b == "B":
                rotate_on = not rotate_on
                auto = auto or 10
            elif b == "X":
                st["screen"] = 0
            elif b == "Y":
                want_refresh = True
            last_rot = now

        if rotate_on and time.ticks_diff(now, last_rot) > auto * 1000:
            st["screen"] = (st["screen"] + 1) % len(ui.SCREENS)
            last_rot = now
            dirty = True

        if not wlan.isconnected():
            st["link"] = False
            wifi_connect()
            continue

        beacon_check()

        if st["server"] and (want_refresh or
                             time.ticks_diff(now, last_poll) > config.POLL_SECONDS * 1000):
            last_poll = now
            try:
                st["data"] = http_get("/data?refresh=1" if want_refresh else "/data")
                recv_at = time.ticks_ms()
                st["link"] = True
                fails = 0
            except Exception as e:
                fails += 1
                if fails >= 3:
                    st["link"] = False
                    st["status"] = ["server " + st["server"], "error: %s" % e]
                    if fails >= 6 and not config.SERVER:
                        st["server"] = ""   # шукаємо сервер знову за маячком
            want_refresh = False
            dirty = True
        elif not st["server"]:
            st["status"] = ["IP " + wlan.ifconfig()[0], "looking for server", "(UDP %d)" % BEACON_PORT]

        if dirty or time.ticks_diff(now, last_draw) > 1000:
            st["elapsed"] = time.ticks_diff(time.ticks_ms(), recv_at) // 1000
            ui.draw(lcd, st)
            lcd.show()
            last_draw = now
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
