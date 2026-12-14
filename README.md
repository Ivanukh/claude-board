# Claude Board: настільний індикатор використання Claude

Raspberry Pi Pico W + Waveshare Pico-LCD-1.3 (240×240, джойстик, 4 кнопки) показує:

| Екран | Що на ньому |
|---|---|
| **LIMITS** | скільки використано 5‑годинного і тижневого ліміту підписки, коли скинеться, окремо Sonnet 7d |
| **USAGE 24H** | графік, як змінювався 5‑годинний ліміт за останню добу |
| **TOKENS 24H** | токени Claude Code по годинах |
| **TOKENS 7D** | токени Claude Code по днях |
| **SESSIONS** | активні сесії Claude Code: працює / чекає на тебе / простоює, модель, заповненість контексту |
| **CLOCK** | годинник + коротко ліміти й токени за сьогодні |

Прев'ю всіх екранів: `preview/all_screens.png`.

## Як це влаштовано

```
Ubuntu (claude_board.py)  ──Wi‑Fi, HTTP JSON кожні 5 с──►  Pico W (main.py) ──SPI──► LCD
   ├─ ліміти: API, яким користується Claude Code (раз на 5 хв)
   ├─ ліміти: statusline-хук Claude Code (миттєво, поки працюєш)
   └─ токени і сесії: локальні логи ~/.claude/projects/*.jsonl
```

Pico сам знаходить сервер у локальній мережі (сервер кожні 3 с розсилає UDP-маячок), тож IP вводити не треба.

### Що важливо знати про дані

* **Ліміти** (5 год / 7 днів) спільні для всього акаунта: у них враховується і claude.ai у браузері, і Claude Code, і хмарні сесії. Їх видно, лише якщо на Ubuntu встановлено Claude Code і в ньому виконано вхід твоїм акаунтом claude.ai.
* Ендпоінт `api.anthropic.com/api/oauth/usage` **не документований**. Ним користується сам Claude Code (команда `/usage`), але Anthropic може його змінити. Він також жорстко обмежує частоту запитів, тому сервер питає не частіше ніж раз на 5 хв, а при помилці 429 чекає довше. Якщо не хочеш ним користуватись, запусти сервер з `--no-api`, і ліміти братимуться лише зі statusline (документований спосіб, але оновлюється тільки поки відкритий Claude Code).
* **Токени та сесії** беруться лише з локального Claude Code на цьому комп'ютері. Чати на claude.ai і хмарні сесії Claude Code туди не потрапляють, бо публічного API для них немає.
* Токен входу Claude Code періодично оновлюється самим Claude Code. Якщо довго його не запускати, на екрані з'явиться `token expired: run claude`; достатньо відкрити `claude` один раз.

## 1. Залізо

Встав Pico W у шилд так, щоб позначка USB на шилді збігалась з USB-роз'ємом Pico. Більше нічого паяти не треба (якщо на Pico вже є гребінки).

## 2. MicroPython на Pico W

1. Завантаж прошивку **Raspberry Pi Pico W** з <https://micropython.org/download/RPI_PICO_W/> (файл `.uf2`, остання стабільна версія).
2. Затисни кнопку BOOTSEL на Pico, підключи USB, відпусти. З'явиться диск `RPI-RP2`.
3. Перетягни `.uf2` на цей диск. Pico перезавантажиться.

## 3. Файли на Pico

Відредагуй `pico/config.py`: впиши назву Wi‑Fi мережі і пароль (Pico W працює лише з 2.4 ГГц).

Потім скопіюй файли, найпростіше через `mpremote`:

```bash
pip install --user mpremote
cd claude-board/pico
mpremote cp config.py lcd.py ui.py main.py :
mpremote reset
```

(Або через Thonny: Файл → Зберегти як → Raspberry Pi Pico, для кожного з 4 файлів.)

Після перезапуску на екрані буде «Waiting for server...» і IP самого Pico.

## 4. Сервер на Ubuntu

Потрібен Python 3 (вже є в Ubuntu) і Claude Code:

```bash
curl -fsSL https://claude.ai/install.sh | bash   # встановити Claude Code
claude                                            # увійти своїм акаунтом claude.ai, потім вийти (/exit)
```

Поклади папку `claude-board` у домашню теку і спробуй:

```bash
python3 ~/claude-board/host/claude_board.py --print   # один раз показати зібрані дані
python3 ~/claude-board/host/claude_board.py           # запустити сервер
```

Протягом кількох секунд Pico знайде сервер і покаже дані. Якщо ввімкнено брандмауер `ufw`, відкрий порт: `sudo ufw allow 8765/tcp`.

Щоб перевірити екрани без реальних даних: `python3 claude_board.py --demo`.

### Автозапуск

```bash
mkdir -p ~/.config/systemd/user
cp ~/claude-board/host/claude-board.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now claude-board
loginctl enable-linger $USER     # щоб працювало і без входу в сесію
```

### Statusline (необов'язково, але дає миттєві ліміти і % контексту сесій)

Додай у `~/.claude/settings.json`:

```json
{
  "statusLine": { "type": "command", "command": "python3 ~/claude-board/host/statusline.py" }
}
```

Унизу Claude Code з'явиться рядок на зразок `Opus | ctx 37% | 5h 25% | 7d 41%`. Якщо в тебе вже є свій statusline, передай його команду через змінну `CLAUDE_BOARD_CHAIN`, і показуватиметься він, а дані все одно збиратимуться.

## Керування

| Кнопка | Дія |
|---|---|
| Джойстик ◄ / ► (або натиснути) | попередній / наступний екран |
| Джойстик ▲ / ▼ | прокрутка списку сесій |
| **A** | яскравість (4 рівні) |
| **B** | увімкнути/вимкнути автоперегортання екранів (кожні 10 с) |
| **X** | одразу на екран LIMITS |
| **Y** | оновити дані зараз |

Заголовок стає червоним, коли 5‑годинний ліміт вище 90 %. Квадратик праворуч угорі зелений, коли є зв'язок із сервером, червоний, коли немає.

## Якщо щось не так

| На екрані | Що робити |
|---|---|
| `Wi-Fi failed` | перевір SSID/пароль у `config.py`, мережа має бути 2.4 ГГц |
| `looking for server` довго | сервер не запущено, або роутер блокує broadcast. Впиши IP комп'ютера в `SERVER = "192.168.x.x:8765"` у `config.py` |
| `no login: run claude` / `token expired` | запусти `claude` на Ubuntu й увійди |
| `api http 429` | API тимчасово обмежив запити, сервер сам зачекає. Дані зі statusline продовжать надходити |
| `ERROR ...` | текст помилки також видно в `mpremote` (`mpremote repl`) |

## Файли

```
pico/   main.py (цикл, Wi‑Fi, кнопки), ui.py (екрани), lcd.py (драйвер ST7789), config.py
host/   claude_board.py (сервер), statusline.py (хук Claude Code), claude-board.service
tools/  preview.py (малює PNG-прев'ю екранів на ПК без Pico)
```
