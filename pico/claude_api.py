# Отримання лімітів підписки Claude прямо з Pico W.
#
# Спосіб 1: GET https://api.anthropic.com/api/oauth/usage (не документований, не витрачає ліміт).
#           Працює лише з токенами, у яких є доступ до профілю; токен від `claude setup-token`
#           його зазвичай не має, тоді переходимо до способу 2 і більше цей шлях не пробуємо.
# Спосіб 2: крихітний запит POST /v1/messages (max_tokens=1) і читання заголовків
#           anthropic-ratelimit-unified-5h-* / -7d-* з відповіді (теж не документовані).
#           Кожен такий запит витрачає дуже малу частку ліміту.
import json
import socket
import ssl
import time

HOST = "api.anthropic.com"
_usage_ok = True


def _parse_iso(s):
    # "2026-02-08T04:59:59.000000+00:00" або "...Z" -> секунди Unix (UTC)
    try:
        d, t = s.split("T")
        y, mo, dd = [int(x) for x in d.split("-")]
        sign, off = 0, 0
        for ch in "+-Z":
            i = t.find(ch, 1) if ch != "Z" else t.find("Z")
            if i > 0:
                if ch != "Z":
                    oh, om = t[i + 1:].split(":")
                    off = int(oh) * 3600 + int(om) * 60
                    sign = 1 if ch == "+" else -1
                t = t[:i]
                break
        hh, mi, ss = t.split(":")
        ss = int(float(ss))
        return time.mktime((y, mo, dd, int(hh), int(mi), ss, 0, 0)) - sign * off
    except Exception:
        return None


def _when(v):
    if v is None:
        return None
    try:
        return float(v)
    except ValueError:
        return _parse_iso(str(v))


def _request(method, path, headers, body=None):
    """Повертає (status, {header: value}, body_bytes). Заголовки — з малих літер."""
    ai = socket.getaddrinfo(HOST, 443)[0][-1]
    s = socket.socket()
    s.settimeout(15)
    try:
        s.connect(ai)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.verify_mode = ssl.CERT_NONE  # на Pico немає сховища кореневих сертифікатів
        s = ctx.wrap_socket(s, server_hostname=HOST)
        req = "%s %s HTTP/1.0\r\nHost: %s\r\n" % (method, path, HOST)
        for k, v in headers.items():
            req += "%s: %s\r\n" % (k, v)
        if body is not None:
            req += "Content-Length: %d\r\n" % len(body)
        req += "\r\n"
        s.write(req.encode())
        if body is not None:
            s.write(body)
        line = s.readline()
        status = int(line.split()[1])
        hdr = {}
        while True:
            line = s.readline()
            if not line or line in (b"\r\n", b"\n"):
                break
            k, _, v = line.decode().partition(":")
            hdr[k.strip().lower()] = v.strip()
        data = s.read(4096) or b""
        return status, hdr, data
    finally:
        s.close()


def _from_usage(j):
    out = {}
    for key, name in (("five_hour", "5h"), ("seven_day", "7d"),
                      ("seven_day_sonnet", "7d_sonnet"), ("seven_day_opus", "7d_opus")):
        w = j.get(key)
        if isinstance(w, dict) and w.get("utilization") is not None:
            out[name] = {"p": float(w["utilization"]), "reset": _when(w.get("resets_at"))}
    return out


def _from_headers(h):
    out = {}
    for win in ("5h", "7d"):
        u = h.get("anthropic-ratelimit-unified-%s-utilization" % win)
        if u is None:
            continue
        p = float(u)
        if p <= 1.0:          # у заголовках це частка 0..1
            p *= 100
        if h.get("anthropic-ratelimit-unified-%s-status" % win) == "rejected":
            p = max(p, 100.0)
        out[win] = {"p": p, "reset": _when(h.get("anthropic-ratelimit-unified-%s-reset" % win))}
    return out


def fetch_limits(token, model):
    """Повертає (limits, source, error). limits: {"5h": {"p": 47.0, "reset": epoch}, ...}"""
    global _usage_ok
    auth = {"Authorization": "Bearer " + token, "anthropic-beta": "oauth-2025-04-20",
            "User-Agent": "claude-board-pico/2.0"}
    if _usage_ok:
        try:
            st, h, b = _request("GET", "/api/oauth/usage", auth)
            if st == 200:
                lim = _from_usage(json.loads(b))
                if lim:
                    return lim, "usage api", ""
            if st in (401, 403):
                _usage_ok = False   # у токена немає доступу до профілю
        except Exception:
            pass
    hdrs = dict(auth)
    hdrs["anthropic-version"] = "2023-06-01"
    hdrs["Content-Type"] = "application/json"
    body = json.dumps({"model": model, "max_tokens": 1,
                       "messages": [{"role": "user", "content": "hi"}]}).encode()
    st, h, b = _request("POST", "/v1/messages", hdrs, body)
    lim = _from_headers(h)
    if lim:
        return lim, "headers", ""
    msg = "http %d" % st
    try:
        msg += ": " + json.loads(b)["error"]["message"]
    except Exception:
        pass
    return None, "", msg
