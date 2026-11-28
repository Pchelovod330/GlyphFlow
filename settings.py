#!/usr/bin/env python3
"""termvideo settings - a small command-line program.

Type a setting number (or a command) to change window-mode options.
Changes are saved to termvideo_settings.json and a running player window
picks them up within a second - no restart needed.
"""
import os
import shutil
import subprocess
import sys

from termvideo import DEFAULTS, DENSITY_SIZES, SETTINGS_FILE, load_settings, save_settings

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.join(HERE, "termvideo.py")

HELP = """
Commands
  1 / density     glyph density, 1-10      (higher = smaller glyphs, more detail)
  2 / height      window height in px      (200-2160, or 0 / auto = automatic)
  3 / brightness  brightness in percent    (10-300, 100 = normal)
  4 / glow        glow strength            (0-3, 0 = off)
  5 / black       black cutoff, 0-100      (pixels this dark or darker stay empty / pure
                                            black; 0 = every pixel gets a symbol)

  You can type a number and then the value, or everything at once:
      density 8   brightness 130   glow 1.2   height 900   black 25

  play <file>     start the player in a window (you can drag a file in here)
  stop            close the player started from here
  reset           restore default settings
  help            show this text
  quit            exit this program (a running player keeps playing)
"""


def nearest_idx(values, v):
    return min(range(len(values)), key=lambda i: abs(values[i] - v))


def get_cfg():
    s = load_settings()
    cfg = dict(DEFAULTS)
    for key in cfg:
        if key in s:
            try:
                cfg[key] = float(s[key]) if key in ("brightness", "glow") else int(float(s[key]))
            except (TypeError, ValueError):
                pass
    return cfg


def show(cfg):
    dens = nearest_idx(DENSITY_SIZES, cfg["font_size"]) + 1
    height = "auto" if not cfg["height"] else f"{cfg['height']} px"
    glow = "off" if cfg["glow"] <= 0 else f"{cfg['glow']:.1f}"
    print()
    print("  Current settings")
    print("  ----------------")
    print(f"  1) density     {dens:>2} / 10   (glyph size {cfg['font_size']} px)")
    print(f"  2) height      {height}")
    print(f"  3) brightness  {int(round(cfg['brightness'] * 100))}%")
    print(f"  4) glow        {glow}")
    print(f"  5) black       {cfg['black_cutoff']}      (darker than this stays pure black)")
    print()


def parse_density(text):
    n = int(text)
    if not 1 <= n <= 10:
        raise ValueError("density must be between 1 and 10")
    return {"font_size": DENSITY_SIZES[n - 1]}


def parse_height(text):
    if text.lower() in ("auto", "0"):
        return {"height": 0}
    n = int(text)
    if not 200 <= n <= 2160:
        raise ValueError("height must be between 200 and 2160 (or 0 / auto)")
    return {"height": n}


def parse_brightness(text):
    n = float(text.rstrip("%"))
    if not 10 <= n <= 300:
        raise ValueError("brightness must be between 10 and 300 (percent)")
    return {"brightness": round(n / 100, 2)}


def parse_glow(text):
    g = float(text)
    if not 0 <= g <= 3:
        raise ValueError("glow must be between 0 and 3")
    return {"glow": round(g, 2)}


def parse_black(text):
    n = int(text)
    if not 0 <= n <= 100:
        raise ValueError("black cutoff must be between 0 and 100")
    return {"black_cutoff": n}


SETTINGS = {
    "1": ("density", parse_density, "Density 1-10: "),
    "2": ("height", parse_height, "Window height in px (or auto): "),
    "3": ("brightness", parse_brightness, "Brightness in percent (100 = normal): "),
    "4": ("glow", parse_glow, "Glow strength 0-3 (0 = off): "),
    "5": ("black", parse_black, "Black cutoff 0-100 (higher = more black): "),
}
NAMES = {name: key for key, (name, _, _) in SETTINGS.items()}


def apply_change(key, raw):
    name, parser, _ = SETTINGS[key]
    try:
        change = parser(raw.strip())
    except ValueError as e:
        msg = str(e)
        if msg.startswith("could not convert") or msg.startswith("invalid literal"):
            msg = f"'{raw}' is not a valid number"
        print(f"  Error: {msg}")
        return False
    cfg = get_cfg()
    cfg.update(change)
    save_settings(cfg)
    return True


def start_player(path, state):
    path = path.strip().strip('"').strip("'")
    if not path:
        print("  Error: no file given. Example:  play C:\\videos\\clip.mp4")
        return
    if not os.path.isfile(path):
        print(f"  Error: file not found: {path}")
        return
    if state.get("proc") and state["proc"].poll() is None:
        state["proc"].terminate()
    exe = sys.executable
    if os.name == "nt":
        pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")   # no extra console window
        if os.path.isfile(pyw):
            exe = pyw
    cmd = [exe, PLAYER, path, "--window", "--loop"]
    if shutil.which("ffplay"):
        cmd.append("--audio")
    state["proc"] = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("  Player started. Change settings here and watch the window update.")


def stop_player(state):
    proc = state.get("proc")
    if proc and proc.poll() is None:
        proc.terminate()
        print("  Player closed.")
    else:
        print("  No player is running from this program.")


def main():
    print("=" * 46)
    print("  termvideo settings")
    print("=" * 46)
    print("  Type 'help' for the list of commands.")
    state = {}
    show(get_cfg())
    while True:
        try:
            line = input("settings> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        parts = line.split(None, 1)
        cmd = parts[0].lower()
        arg = parts[1] if len(parts) > 1 else ""

        if cmd in ("quit", "exit", "q"):
            break
        if cmd in ("help", "?", "h"):
            print(HELP)
        elif cmd in ("show", "s", "list", "ls"):
            show(get_cfg())
        elif cmd in ("reset", "r"):
            save_settings(dict(DEFAULTS))
            print("  Settings reset to defaults.")
            show(get_cfg())
        elif cmd in ("play", "p"):
            start_player(arg or input("  Video file (drag it here): "), state)
        elif cmd in ("stop", "x"):
            stop_player(state)
        elif cmd in SETTINGS or cmd in NAMES:
            key = cmd if cmd in SETTINGS else NAMES[cmd]
            raw = arg or input("  " + SETTINGS[key][2])
            if apply_change(key, raw):
                print("  Saved.")
                show(get_cfg())
        else:
            print(f"  Unknown command: {cmd}   (type 'help')")


if __name__ == "__main__":
    main()
