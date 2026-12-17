#!/usr/bin/env python3
"""
Statusline-хук для Claude Code. Claude Code передає сюди JSON сесії (зокрема
rate_limits.five_hour / seven_day для підписок Pro/Max), скрипт зберігає його
для claude_board.py і друкує короткий рядок статусу.

~/.claude/settings.json:
  "statusLine": {"type": "command", "command": "python3 /ШЛЯХ/statusline.py"}

Якщо у вас уже є свій statusline, передайте його команду через змінну
CLAUDE_BOARD_CHAIN — тоді буде показано його вивід, а дані все одно збережуться.
"""
import json
import os
import subprocess
import sys
import time

BOARD_DIR = os.path.join(os.path.expanduser("~"), ".claude-board")


def write_json(path, obj):
    tmp = path + ".%d.tmp" % os.getpid()
    with open(tmp, "w") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def main():
    raw = sys.stdin.read()
    try:
        d = json.loads(raw)
    except ValueError:
        d = {}
    now = time.time()
    try:
        os.makedirs(os.path.join(BOARD_DIR, "sessions"), exist_ok=True)
        sid = d.get("session_id")
        if sid:
            cw = d.get("context_window") or {}
            write_json(os.path.join(BOARD_DIR, "sessions", "%s.json" % sid), {
                "session_id": sid,
                "model": (d.get("model") or {}).get("display_name"),
                "ctx": cw.get("used_percentage"),
                "cost": (d.get("cost") or {}).get("total_cost_usd"),
                "written_at": now,
            })
        rl = d.get("rate_limits")
        if rl:
            write_json(os.path.join(BOARD_DIR, "limits.json"), {"rate_limits": rl, "written_at": now})
    except OSError:
        pass

    chain = os.environ.get("CLAUDE_BOARD_CHAIN")
    if chain:
        r = subprocess.run(chain, shell=True, input=raw, capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        return
    parts = [(d.get("model") or {}).get("display_name") or "Claude"]
    ctx = (d.get("context_window") or {}).get("used_percentage")
    if ctx is not None:
        parts.append("ctx %d%%" % ctx)
    rl = d.get("rate_limits") or {}
    for k, label in (("five_hour", "5h"), ("seven_day", "7d")):
        w = rl.get(k) or {}
        if w.get("used_percentage") is not None:
            parts.append("%s %d%%" % (label, w["used_percentage"]))
    print(" | ".join(parts))


if __name__ == "__main__":
    main()
