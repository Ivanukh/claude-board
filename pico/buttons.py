# Кнопки й джойстик Pico-LCD-1.3 (активний рівень 0).
import time

from machine import Pin

PINS = (("A", 15), ("B", 17), ("X", 19), ("Y", 21),
        ("UP", 2), ("DOWN", 18), ("LEFT", 16), ("RIGHT", 20), ("CTRL", 3))
REPEAT = ("UP", "DOWN", "LEFT", "RIGHT")   # ці повторюються, якщо тримати

_pin = {n: Pin(p, Pin.IN, Pin.PULL_UP) for n, p in PINS}
_down_at = {n: None for n, _ in PINS}
_next_rep = {n: 0 for n, _ in PINS}
_long_fired = {n: False for n, _ in PINS}


def pressed():
    """Список натискань з минулого виклику. Довге (1.5 с) утримання CTRL дає 'CTRL_LONG'."""
    out = []
    now = time.ticks_ms()
    for n, p in _pin.items():
        down = p.value() == 0
        t0 = _down_at[n]
        if down and t0 is None:
            _down_at[n] = now
            _next_rep[n] = time.ticks_add(now, 400)
            _long_fired[n] = False
            if n != "CTRL":
                out.append(n)
        elif down:
            if n in REPEAT and time.ticks_diff(now, _next_rep[n]) >= 0:
                out.append(n)
                _next_rep[n] = time.ticks_add(now, 120)
            if n == "CTRL" and not _long_fired[n] and time.ticks_diff(now, t0) > 1500:
                out.append("CTRL_LONG")
                _long_fired[n] = True
        elif t0 is not None:
            _down_at[n] = None
            if n == "CTRL" and not _long_fired[n]:
                out.append("CTRL")
    return out


def clear():
    """Чекає, поки все відпущено, і скидає стан (щоб натискання не «перетікало» між екранами)."""
    while any(p.value() == 0 for p in _pin.values()):
        time.sleep_ms(10)
    for n in _down_at:
        _down_at[n] = None
