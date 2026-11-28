# termvideo

Воспроизводит видео/GIF как цветной текст в терминале или окне.

## Установка

Python 3.9+ (Windows 11):
```bash
pip install -r requirements.txt
```
Опционально: `winget install Gyan.FFmpeg` — для звука через ffplay.

## Быстрый запуск

Перетащите видео на `.bat` файл:
| Файл | Режим |
|------|-------|
| `play.bat` | терминал, в цикле |
| `play_window.bat` | окно, в цикле |
| `settings.bat` | настройки |

Или в CLI:
```bash
python termvideo.py video.mp4              # терминал
python termvideo.py anim.gif --loop        # цикл
python termvideo.py video.mp4 --window     # окно
python termvideo.py video.mp4 --window --audio --loop
```

## Управление (окно)
| Клавиша | Действие |
|---------|----------|
| `Space` | пауза/продолжить |
| `F` / `F11` | полноэкранный режим |
| `Esc` / `Q` | выход |
| мышь | изменить размер |

## Настройки (`settings.bat`)
```bash
settings> density 9        # 1-10, выше = мельче символы
settings> height 900       # высота окна или "auto"
settings> brightness 130   # яркость в %
settings> glow 1.2         # свечение (0 = выкл)
settings> black 25         # порог черного (0-100)
settings> play путь/к/файлу
settings> reset
```
Настройки сохраняются в `termvideo_settings.json` и применяются на лету.

## Основные опции CLI
| Опция | Описание |
|-------|----------|
| `--window` | pygame-окно вместо терминала |
| `--loop` | зациклить |
| `--audio` | звук через ffplay |
| `--fps N` | лимит FPS |
| `--width N` | ширина терминала (колонки) |
| `--blocks` | полублоки вместо символов |
| `--chars " .:-=+*#"` | градиент символов |
| `--boost X` | 0=реальная яркость, 1=макс (0.6) |
| `--black-cutoff N` | порог черного 0-255 (16) |
| `--font-size N` | размер глифа (окно) |
| `--brightness X` | множитель яркости (окно) |
| `--glow X` | сила свечения (окно) |
| `--height N` | высота окна (px) |

## Проблемы
- **pip не найден** — установите Python с python.org, галочка *Add to PATH*
- **Кодек не поддерживается** — конвертируйте: `ffmpeg -i in.mkv -c:v libx264 out.mp4`
- **Нет цветов** — используйте Windows Terminal
- **Лаги** — снизьте `--fps`, уменьшите окно/плотность
- **Ошибка окна** — см. `termvideo_error.log`

- Мой совет запускать в play_window.bat | картинка там лучше, чтобы запусить перетащите видео/гифку/картику на этот батник