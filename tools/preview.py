import sys, os, json
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here); sys.path.insert(1, os.path.join(here, '..', 'pico'))
sys.path.insert(2, os.path.join(here, '..', 'host'))
import framebuf, ui
from PIL import Image
import claude_board
out = sys.argv[1]
os.makedirs(out, exist_ok=True)
data = claude_board.demo_payload()
data['time'] = '14:05'
def dec(c):
    c = ((c & 0xFF) << 8) | (c >> 8)
    return ((c >> 11) << 3, ((c >> 5) & 0x3F) << 2, (c & 0x1F) << 3)
def save(fb, name, scale=2):
    im = Image.new('RGB', (240, 240))
    im.putdata([dec(c) for r in fb.px for c in r])
    im.resize((480, 480), Image.NEAREST).save(os.path.join(out, name))
fb = framebuf.FrameBuffer(None, 240, 240, framebuf.RGB565)
imgs = []
for i, n in enumerate(ui.SCREENS):
    st = {'screen': i, 'scroll': 0, 'data': data, 'link': True, 'elapsed': 0, 'server': '192.168.1.50:8765'}
    ui.draw(fb, st); name = '%d_%s.png' % (i+1, n.lower().replace(' ', '_')); save(fb, name); imgs.append(name)
st = {'screen': 0, 'data': None, 'link': False, 'status': ['IP 192.168.1.77', 'looking for server']}
ui.draw(fb, st); save(fb, '0_waiting.png'); imgs.insert(0, '0_waiting.png')
# contact sheet
sheet = Image.new('RGB', (4*500, 2*500), (255,255,255))
for k, n in enumerate(imgs):
    sheet.paste(Image.open(os.path.join(out, n)), ((k%4)*500+10, (k//4)*500+10))
sheet.save(os.path.join(out, 'all_screens.png'))
print(imgs)
