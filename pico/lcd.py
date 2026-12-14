# Драйвер Waveshare Pico-LCD-1.3 (ST7789, 240x240) для MicroPython.
# Піни з вікі Waveshare: DC=GP8 CS=GP9 SCK=GP10 MOSI=GP11 RST=GP12 BL=GP13 (шина SPI1).
import framebuf
from machine import Pin, PWM, SPI

W = 240
H = 240


class LCD(framebuf.FrameBuffer):
    def __init__(self):
        self.buffer = bytearray(W * H * 2)
        super().__init__(self.buffer, W, H, framebuf.RGB565)
        self.cs = Pin(9, Pin.OUT, value=1)
        self.rst = Pin(12, Pin.OUT, value=1)
        self.dc = Pin(8, Pin.OUT, value=1)
        self.spi = SPI(1, 62_500_000, polarity=0, phase=0, sck=Pin(10), mosi=Pin(11), miso=None)
        self.bl = PWM(Pin(13))
        self.bl.freq(1000)
        self.backlight(60)
        self._init()

    def backlight(self, percent):
        self.bl.duty_u16(int(65535 * max(0, min(100, percent)) / 100))

    def _cmd(self, c):
        self.cs(1); self.dc(0); self.cs(0)
        self.spi.write(bytearray([c]))
        self.cs(1)

    def _data(self, b):
        self.cs(1); self.dc(1); self.cs(0)
        self.spi.write(bytearray(b) if isinstance(b, (list, tuple)) else bytearray([b]))
        self.cs(1)

    def _init(self):
        import time
        self.rst(1); time.sleep_ms(10)
        self.rst(0); time.sleep_ms(10)
        self.rst(1); time.sleep_ms(120)
        seq = (
            (0x36, [0x70]),            # орієнтація
            (0x3A, [0x05]),            # 16 біт/піксель
            (0xB2, [0x0C, 0x0C, 0x00, 0x33, 0x33]),
            (0xB7, [0x35]),
            (0xBB, [0x19]),
            (0xC0, [0x2C]),
            (0xC2, [0x01]),
            (0xC3, [0x12]),
            (0xC4, [0x20]),
            (0xC6, [0x0F]),
            (0xD0, [0xA4, 0xA1]),
            (0xE0, [0xD0, 0x04, 0x0D, 0x11, 0x13, 0x2B, 0x3F, 0x54, 0x4C, 0x18, 0x0D, 0x0B, 0x1F, 0x23]),
            (0xE1, [0xD0, 0x04, 0x0C, 0x11, 0x13, 0x2C, 0x3F, 0x44, 0x51, 0x2F, 0x1F, 0x1F, 0x20, 0x23]),
            (0x21, None),              # інверсія (для IPS-панелі)
            (0x11, None),              # вихід зі сну
        )
        for c, d in seq:
            self._cmd(c)
            if d:
                self._data(d)
        time.sleep_ms(120)
        self._cmd(0x29)                # дисплей увімкнено

    def show(self):
        self._cmd(0x2A); self._data([0x00, 0x00, 0x00, 0xEF])
        self._cmd(0x2B); self._data([0x00, 0x00, 0x00, 0xEF])
        self._cmd(0x2C)
        self.cs(1); self.dc(1); self.cs(0)
        self.spi.write(self.buffer)
        self.cs(1)
