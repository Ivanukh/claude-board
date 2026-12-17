# Отримання лімітів із сервера claude_board.py на компʼютері (по Wi-Fi, HTTP).
# Сервер сам бере ліміти так само, як команда /usage у Claude Code, і кожні 3 с
# розсилає в локальну мережу UDP-маячок "CLAUDEBOARD <port>", тож IP вводити не треба.
import json
import socket
import time

BEACON_PORT = 47800


class Server:
    def __init__(self, fixed=""):
        self.fixed = fixed
        self.addr = fixed
        self.fails = 0
        self.sock = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("0.0.0.0", BEACON_PORT))
            s.setblocking(False)
            self.sock = s
        except OSError:
            pass

    def listen(self):
        """Викликати часто: ловить маячок сервера."""
        if self.fixed or self.sock is None:
            return
        try:
            msg, addr = self.sock.recvfrom(64)
        except OSError:
            return
        parts = msg.decode().split()
        if len(parts) == 2 and parts[0] == "CLAUDEBOARD":
            self.addr = "%s:%s" % (addr[0], parts[1])

    def _get(self, path):
        host, _, port = self.addr.partition(":")
        ai = socket.getaddrinfo(host, int(port or 8765))[0][-1]
        s = socket.socket()
        s.settimeout(5)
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
        head, _, body = b"".join(chunks).partition(b"\r\n\r\n")
        if b" 200 " not in head.split(b"\r\n")[0]:
            raise OSError("http")
        return json.loads(body)

    def fetch(self, refresh=False):
        """Повертає (limits, src, err, u24). limits: {"5h": {"p": 47.0, "reset": epoch}, ...}"""
        if not self.addr:
            return None, "", "looking for server", None
        try:
            d = self._get("/data?refresh=1" if refresh else "/data")
        except Exception as e:
            self.fails += 1
            if self.fails >= 3 and not self.fixed:
                self.addr = ""   # шукаємо сервер знову за маячком
            return None, "", "server %r" % e, None
        self.fails = 0
        now = time.time()
        lim = {}
        for k, w in (d.get("lim") or {}).items():
            if isinstance(w, dict) and "p" in w:
                r = w.get("r")
                lim[k] = {"p": w["p"], "reset": (now + r) if r is not None else None}
        return lim, d.get("src", ""), d.get("err", ""), d.get("u24")
