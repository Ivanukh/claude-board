#!/usr/bin/env python3
"""
Claude Board — сервер для Ubuntu, який збирає дані про використання Claude
і віддає їх пристрою (Raspberry Pi Pico W + Waveshare Pico-LCD-1.3) по Wi-Fi.

Джерела даних:
  1. Ліміти підписки (5 год / 7 днів) — з API, яким користується сам Claude Code
     (GET https://api.anthropic.com/api/oauth/usage). Це НЕДОКУМЕНТОВАНИЙ ендпоінт,
     він може змінитись. Токен береться з ~/.claude/.credentials.json
     (зʼявляється після входу в Claude Code своїм акаунтом claude.ai).
  2. Ліміти зі statusline-хука Claude Code (документований спосіб, див. statusline.py).
  3. Токени й активні сесії — з локальних логів Claude Code (~/.claude/projects/**/*.jsonl).

Лише стандартна бібліотека Python 3.8+. Запуск:
    python3 claude_board.py            # сервер на порту 8765
    python3 claude_board.py --demo     # вигадані дані, щоб перевірити екран
    python3 claude_board.py --print    # один раз вивести JSON і вийти
"""
import argparse
import glob
import json
import os
import random
import socket
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOME = os.path.expanduser("~")
BOARD_DIR = os.path.join(HOME, ".claude-board")
HISTORY_FILE = os.path.join(BOARD_DIR, "history.json")
SNAP_DIR = os.path.join(BOARD_DIR, "sessions")
LIMITS_SNAP = os.path.join(BOARD_DIR, "limits.json")

USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
BEACON_PORT = 47800
HISTORY_KEEP = 8 * 86400


def claude_dirs():
    dirs = []
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    if env:
        dirs += [d.strip() for d in env.split(",") if d.strip()]
    dirs += [os.path.join(HOME, ".claude"), os.path.join(HOME, ".config", "claude")]
    seen, out = set(), []
    for d in dirs:
        d = os.path.abspath(d)
        if d not in seen and os.path.isdir(d):
            seen.add(d)
            out.append(d)
    return out


def ascii_only(s, n=40):
    s = "".join(c if 32 <= ord(c) < 127 else "?" for c in str(s))
    return s[:n]


def parse_ts(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


# ----------------------------------------------------------------- ліміти (API)
class LimitsPoller:
    """Опитує /api/oauth/usage не частіше ніж раз на `interval` секунд.
    Ендпоінт жорстко обмежує частоту запитів (429), тому при помилці чекаємо довше."""

    def __init__(self, interval=300, enabled=True):
        self.interval = interval
        self.enabled = enabled
        self.data = None        # нормалізований словник
        self.fetched_at = 0
        self.error = ""
        self.next_try = 0
        self.backoff = interval
        self.lock = threading.Lock()

    def token(self):
        for d in claude_dirs():
            p = os.path.join(d, ".credentials.json")
            try:
                with open(p) as f:
                    j = json.load(f)
                oa = j.get("claudeAiOauth") or {}
                tok = oa.get("accessToken")
                exp = oa.get("expiresAt")  # мілісекунди
                if tok:
                    if exp and exp / 1000 < time.time():
                        self.error = "token expired: run claude"
                        return None
                    return tok
            except (OSError, ValueError):
                continue
        self.error = "no login: run claude"
        return None

    def poll(self, force=False):
        if not self.enabled:
            return
        now = time.time()
        if not force and now < self.next_try:
            return
        if force and now - self.fetched_at < 60:
            return  # навіть примусово — не частіше разу на хвилину
        tok = self.token()
        if not tok:
            self.next_try = now + 60
            return
        req = urllib.request.Request(USAGE_URL, headers={
            "Authorization": "Bearer " + tok,
            "anthropic-beta": "oauth-2025-04-20",
            "User-Agent": "claude-board/1.0",
            "Accept": "application/json",
        })
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                raw = json.load(r)
            with self.lock:
                self.data = normalize_oauth(raw)
                self.fetched_at = now
                self.error = ""
            self.backoff = self.interval
            self.next_try = now + self.interval
        except urllib.error.HTTPError as e:
            self.error = "api http %d" % e.code
            if e.code == 429:
                self.backoff = min(self.backoff * 2, 3600)
            elif e.code == 401:
                self.error = "token rejected: run claude"
            self.next_try = now + self.backoff
        except Exception as e:  # мережа тощо
            self.error = ascii_only("api: %s" % type(e).__name__, 24)
            self.next_try = now + 120


def iso_or_epoch(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return parse_ts(str(v))


def normalize_oauth(raw):
    out = {}
    for key, name in (("five_hour", "5h"), ("seven_day", "7d"),
                      ("seven_day_sonnet", "7d_sonnet"), ("seven_day_opus", "7d_opus")):
        w = raw.get(key)
        if isinstance(w, dict) and w.get("utilization") is not None:
            out[name] = {"p": float(w["utilization"]), "reset": iso_or_epoch(w.get("resets_at"))}
    ex = raw.get("extra_usage")
    if isinstance(ex, dict) and ex.get("is_enabled"):
        out["extra"] = {"p": ex.get("utilization"), "used": ex.get("used_credits"),
                        "limit": ex.get("monthly_limit")}
    return out


def statusline_limits():
    """Ліміти, які записав statusline.py (документовані поля Claude Code)."""
    try:
        with open(LIMITS_SNAP) as f:
            j = json.load(f)
    except (OSError, ValueError):
        return None, 0
    rl = j.get("rate_limits") or {}
    out = {}
    for key, name in (("five_hour", "5h"), ("seven_day", "7d")):
        w = rl.get(key)
        if isinstance(w, dict) and w.get("used_percentage") is not None:
            out[name] = {"p": float(w["used_percentage"]), "reset": iso_or_epoch(w.get("resets_at"))}
    return out, j.get("written_at", 0)


# ------------------------------------------------------------ логи Claude Code
class LogScanner:
    """Інкрементально читає ~/.claude/projects/**/*.jsonl."""

    def __init__(self):
        self.offsets = {}        # path -> байтовий зсув
        self.seen = set()        # (message.id, requestId) — дедуплікація
        self.events = []         # (ts, tokens, output_tokens)
        self.sessions = {}       # path -> dict

    def scan(self):
        now = time.time()
        files = []
        for d in claude_dirs():
            files += glob.glob(os.path.join(d, "projects", "*", "*.jsonl"))
        for path in files:
            try:
                st = os.stat(path)
            except OSError:
                continue
            if st.st_mtime < now - HISTORY_KEEP:
                continue
            off = self.offsets.get(path, 0)
            if st.st_size < off:
                off = 0
            if st.st_size == off:
                if path in self.sessions:
                    self.sessions[path]["mtime"] = st.st_mtime
                continue
            try:
                with open(path, "rb") as f:
                    f.seek(off)
                    chunk = f.read()
            except OSError:
                continue
            end = chunk.rfind(b"\n")
            if end < 0:
                continue
            self.offsets[path] = off + end + 1
            sess = self.sessions.setdefault(path, {"id": os.path.basename(path)[:-6],
                                                   "name": "", "state": "", "model": ""})
            sess["mtime"] = st.st_mtime
            for line in chunk[:end].split(b"\n"):
                self._line(line, sess)
        cutoff = now - HISTORY_KEEP
        self.events = [e for e in self.events if e[0] >= cutoff]
        for p in list(self.sessions):
            if self.sessions[p]["mtime"] < now - 86400:
                del self.sessions[p]

    def _line(self, line, sess):
        try:
            e = json.loads(line)
        except ValueError:
            return
        t = e.get("type")
        if t not in ("user", "assistant"):
            return
        if e.get("isSidechain"):
            pass  # субагенти теж рахуємо у токени, але стан сесії беремо з головної гілки
        cwd = e.get("cwd")
        if cwd:
            sess["name"] = os.path.basename(cwd.rstrip("/")) or cwd
        msg = e.get("message") or {}
        if not e.get("isSidechain"):
            if t == "assistant":
                sess["state"] = "wait" if msg.get("stop_reason") == "end_turn" else "work"
                if msg.get("model") and not msg["model"].startswith("<"):
                    sess["model"] = msg["model"]
            else:
                sess["state"] = "work"
        if t != "assistant":
            return
        u = msg.get("usage")
        ts = parse_ts(e.get("timestamp", ""))
        if not u or ts is None:
            return
        key = (msg.get("id"), e.get("requestId"))
        if key[0] and key[1]:
            if key in self.seen:
                return
            self.seen.add(key)
        out_t = u.get("output_tokens") or 0
        tok = (u.get("input_tokens") or 0) + out_t + (u.get("cache_creation_input_tokens") or 0)
        self.events.append((ts, tok, out_t))

    def hourly(self, hours=24):
        now = datetime.now()
        start = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=hours - 1)
        s0 = start.timestamp()
        b = [0] * hours
        for ts, tok, _ in self.events:
            i = int((ts - s0) // 3600)
            if 0 <= i < hours:
                b[i] += tok
        return b, start.hour

    def daily(self, days=7):
        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        b = [0] * days
        labels = []
        for i in range(days):
            d = today - timedelta(days=days - 1 - i)
            labels.append(d.strftime("%a")[:2])
            s, e = d.timestamp(), (d + timedelta(days=1)).timestamp()
            b[i] = sum(t for ts, t, _ in self.events if s <= ts < e)
        return b, labels

    def today_stats(self):
        s = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        ev = [e for e in self.events if e[0] >= s]
        return {"tok": sum(e[1] for e in ev), "out": sum(e[2] for e in ev), "msgs": len(ev)}

    def active(self, window=1800):
        now = time.time()
        res = []
        for s in self.sessions.values():
            age = now - s["mtime"]
            if age > window:
                continue
            state = s["state"]
            if state == "work" and age > 300:
                state = "idle"  # давно нічого не писалось — мабуть, зависло або закрите
            res.append({"id": s["id"], "n": ascii_only(s["name"] or "?", 20), "st": state or "idle",
                        "a": int(age), "m": short_model(s["model"])})
        res.sort(key=lambda r: r["a"])
        return res[:8]


def short_model(m):
    m = (m or "").lower()
    for k in ("opus", "sonnet", "haiku", "fable"):
        if k in m:
            return k.capitalize()
    return ascii_only(m, 8)


def session_snapshots():
    """Контекст і вартість сесій зі statusline.py (за session_id)."""
    out = {}
    for p in glob.glob(os.path.join(SNAP_DIR, "*.json")):
        try:
            if time.time() - os.path.getmtime(p) > 86400:
                os.remove(p)
                continue
            with open(p) as f:
                j = json.load(f)
            out[j.get("session_id")] = j
        except (OSError, ValueError):
            pass
    return out


# ---------------------------------------------------------------- історія %
class History:
    def __init__(self):
        self.rows = []  # [ts, p5h, p7d]
        try:
            with open(HISTORY_FILE) as f:
                self.rows = json.load(f)
        except (OSError, ValueError):
            pass
        self.dirty = False

    def add(self, ts, p5, p7):
        if self.rows and ts - self.rows[-1][0] < 120 and self.rows[-1][1] == p5:
            return
        self.rows.append([int(ts), p5, p7])
        cutoff = time.time() - HISTORY_KEEP
        self.rows = [r for r in self.rows if r[0] >= cutoff]
        self.dirty = True

    def save(self):
        if not self.dirty:
            return
        os.makedirs(BOARD_DIR, exist_ok=True)
        tmp = HISTORY_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.rows, f)
        os.replace(tmp, HISTORY_FILE)
        self.dirty = False

    def series(self, hours=24, points=48):
        """Значення 5h% по 30-хв кошиках (останнє значення в кошику, -1 = немає даних)."""
        now = time.time()
        step = hours * 3600 / points
        start = now - hours * 3600
        out = [-1] * points
        for ts, p5, _ in self.rows:
            i = int((ts - start) // step)
            if 0 <= i < points and p5 is not None:
                out[i] = int(round(p5))
        return out


# ------------------------------------------------------------- збір у пакет
class Board:
    def __init__(self, args):
        self.args = args
        self.poller = LimitsPoller(args.api_interval, enabled=not args.no_api)
        self.logs = LogScanner()
        self.hist = History()
        self.lock = threading.Lock()
        self.payload = {}

    def refresh(self, force=False):
        self.poller.poll(force=force)
        self.logs.scan()
        now = time.time()

        api, api_t = self.poller.data, self.poller.fetched_at
        sl, sl_t = statusline_limits()
        # беремо свіжіше джерело, але з API доповнюємо поля, яких нема в statusline
        if sl and sl_t > api_t:
            limits, src, age = dict(api or {}), "statusline", now - sl_t
            limits.update(sl)
        elif api:
            limits, src, age = dict(api), "api", now - api_t
        else:
            limits, src, age = {}, "none", 0
        for k, w in list(limits.items()):
            if isinstance(w, dict) and w.get("reset"):
                left = w["reset"] - now
                if left <= 0:   # вікно вже скинулось
                    w = dict(w, p=0.0)
                    left = 0
                limits[k] = {"p": round(w["p"], 1), "r": int(left)}
        if "5h" in limits:
            self.hist.add(now - age, limits["5h"]["p"], (limits.get("7d") or {}).get("p"))
            self.hist.save()

        snaps = session_snapshots()
        sessions = self.logs.active()
        for s in sessions:
            sn = snaps.get(s.pop("id"))
            if sn:
                s["c"] = sn.get("ctx")
                if sn.get("model"):
                    s["m"] = ascii_only(sn["model"], 10)
        hourly, h0 = self.logs.hourly()
        daily, dl = self.logs.daily()
        lt = time.localtime()
        payload = {
            "v": 1,
            "time": "%02d:%02d" % (lt.tm_hour, lt.tm_min),
            "sec": lt.tm_sec,
            "lim": limits,
            "src": src,
            "age": int(age),
            "err": self.poller.error,
            "u24": self.hist.series(),
            "h": hourly, "h0": h0,
            "d": daily, "dl": dl,
            "today": self.logs.today_stats(),
            "s": sessions,
        }
        with self.lock:
            self.payload = payload

    def get(self):
        with self.lock:
            return self.payload


def demo_payload():
    t = time.time()
    p5 = 30 + 25 * (1 + __import__("math").sin(t / 60)) / 2
    lt = time.localtime()
    u24 = []
    v = 0
    for i in range(48):
        v = 0 if i % 10 == 0 else min(100, v + random.randint(0, 12))
        u24.append(v if i % 17 else -1)
    return {
        "v": 1, "time": "%02d:%02d" % (lt.tm_hour, lt.tm_min), "sec": lt.tm_sec,
        "lim": {"5h": {"p": round(p5, 1), "r": 2 * 3600 + 13 * 60},
                "7d": {"p": 41.2, "r": 3 * 86400 + 5 * 3600},
                "7d_sonnet": {"p": 12.0, "r": 3 * 86400 + 5 * 3600}},
        "src": "demo", "age": 4, "err": "",
        "u24": u24,
        "h": [random.randint(0, 400000) if 8 < (i + 5) % 24 < 22 else 0 for i in range(24)],
        "h0": (lt.tm_hour + 1) % 24,
        "d": [random.randint(200000, 3000000) for _ in range(7)],
        "dl": ["Tu", "We", "Th", "Fr", "Sa", "Su", "Mo"],
        "today": {"tok": 1834000, "out": 211000, "msgs": 342},
        "s": [{"n": "claude-board", "st": "work", "a": 3, "m": "Opus", "c": 37},
              {"n": "home-server", "st": "wait", "a": 95, "m": "Sonnet", "c": 64},
              {"n": "thesis-notes", "st": "idle", "a": 1260, "m": "Opus", "c": 12}],
    }


# ----------------------------------------------------------------- мережа
def make_handler(board):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/data"):
                if "refresh=1" in self.path and not board.args.demo:
                    board.refresh(force=True)
                body = json.dumps(demo_payload() if board.args.demo else board.get(),
                                  separators=(",", ":")).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *a):
            if board.args.verbose:
                super().log_message(*a)
    return H


def beacon(port, stop):
    """Розсилає в локальну мережу UDP-маячок, щоб Pico сам знайшов сервер."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    msg = ("CLAUDEBOARD %d" % port).encode()
    while not stop.wait(3):
        try:
            s.sendto(msg, ("255.255.255.255", BEACON_PORT))
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser(description="Claude Board server")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--interval", type=int, default=10, help="як часто перечитувати логи, с")
    ap.add_argument("--api-interval", type=int, default=300, help="як часто питати API лімітів, с (не менше 120)")
    ap.add_argument("--no-api", action="store_true", help="не звертатись до API лімітів, лише statusline")
    ap.add_argument("--no-beacon", action="store_true")
    ap.add_argument("--demo", action="store_true", help="віддавати вигадані дані")
    ap.add_argument("--print", action="store_true", help="зібрати дані, вивести JSON і вийти")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    args.api_interval = max(120, args.api_interval)

    board = Board(args)
    if args.print:
        print(json.dumps(demo_payload() if args.demo else (board.refresh() or board.get()), indent=1))
        return

    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                if not args.demo:
                    board.refresh()
            except Exception as e:
                print("refresh error:", e)
            stop.wait(args.interval)

    threading.Thread(target=loop, daemon=True).start()
    if not args.no_beacon:
        threading.Thread(target=beacon, args=(args.port, stop), daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", args.port), make_handler(board))
    print("Claude Board server: http://0.0.0.0:%d/data  (Ctrl+C щоб зупинити)" % args.port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()


if __name__ == "__main__":
    main()
