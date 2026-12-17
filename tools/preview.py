# Малює PNG-прев'ю екранів на компʼютері (потрібен Pillow): python3 tools/preview.py preview
import os
import random
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
sys.path.insert(1, os.path.join(here, '..', 'pico'))
import framebuf  # noqa: E402  (імітація з tools/framebuf.py)
import ui  # noqa: E402
from PIL import Image  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else 'preview'
os.makedirs(out, exist_ok=True)
random.seed(3)
u24, v = [], 0
for i in range(48):
    v = 0 if i % 10 == 0 else min(100, v + random.randint(0, 12))
    u24.append(v if i % 17 else -1)
data = {
    'time': '14:05',
    'lim': {'5h': {'p': 39.0, 'r': 2 * 3600 + 13 * 60},
            '7d': {'p': 41.2, 'r': 3 * 86400 + 5 * 3600},
            '7d_sonnet': {'p': 12.0, 'r': 3 * 86400}},
    'src': 'api', 'age': 180, 'err': '', 'u24': u24,
}


def dec(c):
    c = ((c & 0xFF) << 8) | (c >> 8)
    return ((c >> 11) << 3, ((c >> 5) & 0x3F) << 2, (c & 0x1F) << 3)


def save(fb, name):
    im = Image.new('RGB', (240, 240))
    im.putdata([dec(c) for r in fb.px for c in r])
    im.resize((480, 480), Image.NEAREST).save(os.path.join(out, name))
    return name


fb = framebuf.FrameBuffer(None, 240, 240, framebuf.RGB565)
names = []
for i, n in enumerate(ui.SCREENS):
    st = {'screen': i, 'data': data, 'link': True, 'elapsed': 0, 'ip': '192.168.1.77', 'server': '192.168.1.50:8765'}
    ui.draw(fb, st)
    names.append(save(fb, '%d_%s.png' % (i + 1, n.lower().replace(' ', '_'))))
import wifi_setup  # noqa: E402
nets = [('Office', -48, True), ('Home', -52, True), ('Cafe Free', -71, False),
        ('TP-Link_3F2A', -78, True), ('Neighbors', -86, True)]
wifi_setup.draw_list(fb, nets, 1, 0, {'Home': 'x'})
names.append(save(fb, '4_wifi_list.png'))
wifi_setup.draw_keyboard(fb, 'Office', 'Sunny2026', 0, 2, 3, True)
names.append(save(fb, '5_wifi_keyboard.png'))
cols = 3
sheet = Image.new('RGB', (cols * 500, ((len(names) + cols - 1) // cols) * 500), (255, 255, 255))
for k, n in enumerate(names):
    sheet.paste(Image.open(os.path.join(out, n)), ((k % cols) * 500 + 10, (k // cols) * 500 + 10))
sheet.save(os.path.join(out, 'all_screens.png'))
print(names)
