# Мінімальна імітація модуля framebuf MicroPython (для прев'ю на ПК).
import re
RGB565 = 1
MONO_HLSB = 3
_src = open(__file__.rsplit('/',1)[0] + '/font8x8.h').read()
_body = _src.split('font_petme128_8x8[]')[1]
_b = [int(x, 16) for x in re.findall(r'0x[0-9a-fA-F]{2}', re.sub(r'//[^\n]*', '', _body))]
FONT = [_b[i:i+8] for i in range(0, len(_b), 8)]

class FrameBuffer:
    def __init__(self, buf, w, h, fmt):
        self.w, self.h, self.fmt = w, h, fmt
        self.px = [[0]*w for _ in range(h)]
    def fill(self, c):
        for r in self.px:
            for i in range(self.w): r[i] = c
    def pixel(self, x, y, c=None):
        if 0 <= x < self.w and 0 <= y < self.h:
            if c is None: return self.px[y][x]
            self.px[y][x] = c
        elif c is None: return 0
    def fill_rect(self, x, y, w, h, c):
        for yy in range(max(0,y), min(self.h, y+h)):
            r = self.px[yy]
            for xx in range(max(0,x), min(self.w, x+w)): r[xx] = c
    def hline(self, x, y, w, c): self.fill_rect(x, y, w, 1, c)
    def vline(self, x, y, h, c): self.fill_rect(x, y, 1, h, c)
    def rect(self, x, y, w, h, c):
        self.hline(x,y,w,c); self.hline(x,y+h-1,w,c); self.vline(x,y,h,c); self.vline(x+w-1,y,h,c)
    def text(self, s, x, y, c=1):
        for ch in s:
            o = ord(ch)
            if o < 32 or o > 127: o = 127
            cols = FONT[o-32]
            for cx, bits in enumerate(cols):
                for cy in range(8):
                    if bits >> cy & 1: self.pixel(x+cx, y+cy, c)
            x += 8
