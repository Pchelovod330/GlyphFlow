#!/usr/bin/env python3
"""termvideo — play any video/gif in the terminal in color.

Default mode: every cell is a real character (picked by pixel brightness,
dark -> light) painted in the pixel's own color on a black background.
--blocks mode: "▀" half-blocks, two pixels per cell (smoother, not text-like).

Usage:
    python termvideo.py video.mp4
    python termvideo.py anim.gif --loop
    python termvideo.py video.mp4 --audio --fps 24
    python termvideo.py video.mp4 --width 100
    python termvideo.py video.mp4 --blocks
    python termvideo.py video.mp4 --chars " .:-=+*#%@"
    python termvideo.py video.mp4 --window            (pygame window with glow)
    python termvideo.py video.mp4 --window --font-size 6 --glow 1.2 --brightness 1.3

Window controls: SPACE pause, F / F11 fullscreen, ESC / Q quit; the window can
be resized with the mouse.

Window-mode settings (density, window height, brightness, glow) live in
termvideo_settings.json. Edit them with the separate program  settings.py  -
a running window picks the changes up within a second.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np


def enable_ansi_on_windows():
    """Turn on ANSI/VT escape sequence support in the Windows console."""
    if os.name != "nt":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        for handle_id in (-11, -12):  # stdout, stderr
            handle = kernel32.GetStdHandle(handle_id)
            mode = ctypes.c_ulong()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        os.system("")  # old trick, also enables VT mode


# Pre-built escape strings for every 0..255 value (much faster than formatting per cell)
FG = [f"\x1b[38;2;{i}" for i in range(256)]
BG = [f"\x1b[48;2;{i}" for i in range(256)]
NUM = [f";{i}" for i in range(256)]


def frame_to_ansi(frame_rgb: np.ndarray) -> bytes:
    """frame_rgb: (H, W, 3) uint8, H must be even. Returns ANSI string for H/2 rows."""
    h, w, _ = frame_rgb.shape
    top = frame_rgb[0::2]
    bot = frame_rgb[1::2]
    lines = []
    for y in range(h // 2):
        t = top[y].tolist()
        b = bot[y].tolist()
        parts = []
        prev_t = prev_b = None
        for x in range(w):
            tr = t[x]
            br = b[x]
            s = ""
            if tr != prev_t:
                s += FG[tr[0]] + NUM[tr[1]] + NUM[tr[2]] + "m"
                prev_t = tr
            if br != prev_b:
                s += BG[br[0]] + NUM[br[1]] + NUM[br[2]] + "m"
                prev_b = br
            parts.append(s + "▀")
        lines.append("".join(parts))
    return ("\x1b[H" + "\x1b[0m\r\n".join(lines) + "\x1b[0m").encode("utf-8")


DEFAULT_RAMP = " .'`,:;-~+=*i1tfLCG08#%@"


def make_lut(ramp: str) -> np.ndarray:
    """gray 0..255 -> index into ramp"""
    idx = (np.arange(256) / 255.0 * (len(ramp) - 1)).round().astype(np.int32)
    return idx


def frame_to_ascii(frame_rgb: np.ndarray, ramp: str, lut: np.ndarray, boost: float,
                   cutoff: int = 0) -> bytes:
    """One character per pixel: glyph = brightness, color = pixel color (brightened)."""
    h, w, _ = frame_rgb.shape
    f = frame_rgb.astype(np.float32)
    gray = (0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]).astype(np.uint8)
    glyph_idx = lut[gray]
    glyph_idx[f.max(axis=2) <= cutoff] = 0          # (near-)black stays empty
    # make colors bright so they stay readable on black: scale so the max channel -> 255
    mx = np.maximum(f.max(axis=2, keepdims=True), 1.0)
    col = np.clip(f * (255.0 / mx) ** boost + 0, 0, 255).astype(np.uint8)
    glyph_l = glyph_idx.tolist()
    col_l = col.tolist()
    lines = []
    for y in range(h):
        gr = glyph_l[y]
        cr = col_l[y]
        parts = []
        prev = None
        for x in range(w):
            g = gr[x]
            if g == 0:                  # background: just a space, no color needed
                parts.append(" ")
                continue
            c = cr[x]
            if c != prev:
                parts.append(FG[c[0]] + NUM[c[1]] + NUM[c[2]] + "m" + ramp[g])
                prev = c
            else:
                parts.append(ramp[g])
        lines.append("".join(parts))
    return ("\x1b[H\x1b[0m" + "\x1b[0m\r\n".join(lines) + "\x1b[0m").encode("utf-8")


def fit_size_ascii(src_w, src_h, max_cols, max_rows, force_width=None):
    """One cell = one sample; a terminal cell is ~2x taller than wide."""
    if force_width:
        cols = force_width
        rows = max(1, int(round(cols * src_h / src_w * 0.5)))
        return cols, rows
    scale = min(max_cols / src_w, max_rows / (src_h * 0.5))
    return max(2, int(src_w * scale)), max(1, int(src_h * 0.5 * scale))


def fit_size(src_w, src_h, max_cols, max_rows, force_width=None):
    """Pick output pixel size. One cell = 1 px wide, 2 px tall."""
    if force_width:
        cols = force_width
        px_h = int(round(cols * src_h / src_w))
        rows = max(1, px_h // 2)
        return cols, rows * 2
    max_px_h = max_rows * 2
    scale = min(max_cols / src_w, max_px_h / src_h)
    cols = max(2, int(src_w * scale))
    px_h = max(2, int(src_h * scale))
    px_h -= px_h % 2
    return cols, px_h


def start_audio(path):
    if shutil.which("ffplay") is None:
        print("ffplay not found (install ffmpeg) — playing without sound", file=sys.stderr)
        return None
    extra = {"creationflags": 0x08000000} if os.name == "nt" else {}   # CREATE_NO_WINDOW
    return subprocess.Popen(
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        **extra,
    )


def play(args):
    cap = cv2.VideoCapture(args.path)
    if not cap.isOpened():
        sys.exit(f"Cannot open: {args.path}")

    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    if src_fps <= 1 or src_fps > 240:
        src_fps = 30.0
    fps = args.fps or src_fps
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    term = shutil.get_terminal_size((120, 40))
    if args.blocks:
        cols, px_h = fit_size(src_w, src_h, term.columns, term.lines - 1, args.width)
    else:
        cols, px_h = fit_size_ascii(src_w, src_h, term.columns, term.lines - 1, args.width)
    ramp = args.chars
    lut = make_lut(ramp)
    cutoff = args.black_cutoff if args.black_cutoff is not None else \
        load_settings().get("black_cutoff", DEFAULTS["black_cutoff"])
    out = sys.stdout.buffer

    enable_ansi_on_windows()
    out.write(b"\x1b[?1049h\x1b[?25l\x1b[2J")  # alt screen, hide cursor, clear
    out.flush()

    audio = None
    try:
        while True:
            if args.audio:
                audio = start_audio(args.path)
            start = time.perf_counter()
            frame_idx = 0          # frames read from the file
            shown = 0
            dropped = 0
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                # where should we be on the clock right now?
                due = frame_idx / src_fps
                now = time.perf_counter() - start
                frame_idx += 1
                # only show frames at the target fps
                if shown / fps > due + 1e-9 and fps < src_fps:
                    continue
                if now - due > 0.1:        # we're late — drop the frame
                    dropped += 1
                    continue
                small = cv2.resize(frame, (cols, px_h), interpolation=cv2.INTER_AREA)
                rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                if args.blocks:
                    out.write(frame_to_ansi(rgb))
                else:
                    out.write(frame_to_ascii(rgb, ramp, lut, args.boost, cutoff))
                out.flush()
                shown += 1
                delay = due - (time.perf_counter() - start)
                if delay > 0:
                    time.sleep(delay)
            if audio:
                audio.terminate()
            if not args.loop:
                break
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    except KeyboardInterrupt:
        pass
    finally:
        if audio:
            audio.terminate()
        out.write(b"\x1b[0m\x1b[?25h\x1b[?1049l")  # reset, show cursor, leave alt screen
        out.flush()
        cap.release()


# ----------------------------------------------------------------------------
# Window mode (pygame): tiny colored glyphs + glow, like the "ASCII art" demos
# ----------------------------------------------------------------------------

def compose_text_image(gi, col, atlas):
    """gi: (rows, cols) glyph indexes, col: (rows, cols, 3) uint8 colors,
    atlas: (n_chars, ch, cw) uint8 glyph coverage (0..255).
    Returns (rows*ch, cols*cw, 3) uint8 image."""
    rows, cols = gi.shape
    n, ch, cw = atlas.shape
    mask = atlas[gi]                                            # (rows, cols, ch, cw)
    img = (mask[..., None].astype(np.uint16) * col[:, :, None, None, :]) // 255
    img = img.astype(np.uint8).transpose(0, 2, 1, 3, 4)          # (rows, ch, cols, cw, 3)
    return np.ascontiguousarray(img.reshape(rows * ch, cols * cw, 3))


def add_glow(img, strength):
    """Cheap bloom: blur a downscaled copy and add it back."""
    if strength <= 0:
        return img
    h, w = img.shape[:2]
    small = cv2.resize(img, (max(1, w // 4), max(1, h // 4)), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), 2.0)
    big = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    return cv2.addWeighted(img, 1.0, big, float(strength), 0)


SETTINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "termvideo_settings.json")
DENSITY_SIZES = [18, 15, 13, 11, 10, 9, 8, 7, 6, 5]    # glyph size in px: density 1 = sparse ... 10 = dense
DEFAULTS = {"font_size": 8, "brightness": 1.0, "glow": 0.8, "height": 0,   # height 0 = auto
            "black_cutoff": 16}      # pixels this dark (0-255) or darker stay empty / pure black


def load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_settings(d):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=2)
    except Exception:
        pass


def nearest_idx(values, v):
    return min(range(len(values)), key=lambda i: abs(values[i] - v))


def build_atlas(pygame, ramp, font_size):
    """Render every ramp character to a small coverage bitmap."""
    names = "consolas,couriernew,dejavusansmono,liberationmono,monospace"
    font = pygame.font.SysFont(names, font_size)
    cw, ch = font.size("M")
    atlas = np.zeros((len(ramp), ch, cw), dtype=np.uint8)
    for i, c in enumerate(ramp):
        if c == " ":
            continue
        glyph = font.render(c, True, (255, 255, 255))
        # draw on an opaque black surface so brightness == glyph coverage
        canvas = pygame.Surface((cw, ch))
        canvas.fill((0, 0, 0))
        canvas.blit(glyph, (0, 0))
        arr = pygame.surfarray.array3d(canvas).max(axis=2).T    # (ch, cw)
        atlas[i] = arr
    if atlas.max() == 0:
        sys.exit("Could not render the font (all glyphs empty). Try --font-size 10")
    return atlas, cw, ch


def play_window(args):
    try:
        import pygame
    except ImportError:
        sys.exit("pygame is not installed. Run:  py -m pip install pygame")

    cap = cv2.VideoCapture(args.path)
    if not cap.isOpened():
        sys.exit(f"Cannot open: {args.path}")
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    if src_fps <= 1 or src_fps > 240:
        src_fps = 30.0
    fps = args.fps or src_fps
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    pygame.init()
    pygame.font.init()
    info = pygame.display.Info()
    desktop_w, desktop_h = info.current_w, info.current_h      # read BEFORE set_mode
    ramp = args.chars
    lut = make_lut(ramp)

    # ---- settings: command line > settings file > defaults ------------------
    saved = load_settings()

    def num(v, lo, hi, default):
        try:
            return min(hi, max(lo, float(v)))
        except (TypeError, ValueError):
            return default

    cfg = {
        "font_size": int(num(args.font_size if args.font_size is not None else saved.get("font_size"),
                             3, 40, DEFAULTS["font_size"])),
        "brightness": num(args.brightness if args.brightness is not None else saved.get("brightness"),
                          0.1, 3.0, DEFAULTS["brightness"]),
        "glow": num(args.glow if args.glow is not None else saved.get("glow"),
                    0.0, 3.0, DEFAULTS["glow"]),
        "black_cutoff": num(args.black_cutoff if args.black_cutoff is not None else saved.get("black_cutoff"),
                            0, 100, DEFAULTS["black_cutoff"]),
    }
    wanted_h = int(num(args.height if args.height else saved.get("height"), 0, 4320, 0))
    applied_h = wanted_h                                        # 0 = auto

    def window_size_for(height):
        height = min(int(height), int(desktop_h * 0.95))
        width = int(height * src_w / src_h)
        if width > int(desktop_w * 0.95):
            width = int(desktop_w * 0.95)
            height = int(width * src_h / src_w)
        return max(width, 200), max(height, 200)

    atlas, cw, ch = build_atlas(pygame, ramp, cfg["font_size"])
    layout_state = {}

    def layout(w, h):
        """Fit the video into a w x h window (centered, black bars if needed)."""
        scale = min(w / src_w, h / src_h)
        cols = max(2, int(src_w * scale) // cw)
        rows = max(2, int(src_h * scale) // ch)
        layout_state.update(cols=cols, rows=rows,
                            ox=(w - cols * cw) // 2, oy=(h - rows * ch) // 2)

    screen = pygame.display.set_mode(window_size_for(wanted_h or int(desktop_h * 0.85)),
                                     pygame.RESIZABLE)
    windowed_size = screen.get_size()
    fullscreen = False
    layout(*windowed_size)
    pygame.display.set_caption(os.path.basename(args.path))

    def apply_height(height):
        nonlocal screen, windowed_size
        screen = pygame.display.set_mode(window_size_for(height or int(desktop_h * 0.85)),
                                         pygame.RESIZABLE)
        windowed_size = screen.get_size()
        layout(*windowed_size)

    def toggle_fullscreen():
        nonlocal screen, fullscreen
        fullscreen = not fullscreen
        if fullscreen:
            screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            screen = pygame.display.set_mode(windowed_size, pygame.RESIZABLE)
        layout(*screen.get_size())

    # ---- live reload of the settings file (written by settings.py) ----------
    def mtime():
        try:
            return os.path.getmtime(SETTINGS_FILE)
        except OSError:
            return 0.0

    last_mtime = mtime()
    last_poll = time.perf_counter()

    def poll_settings():
        """Returns True when something visible changed."""
        nonlocal last_mtime, atlas, cw, ch, applied_h
        m = mtime()
        if m == last_mtime:
            return False
        last_mtime = m
        new = load_settings()
        changed = False
        fs = int(num(new.get("font_size"), 3, 40, cfg["font_size"]))
        if fs != cfg["font_size"]:
            cfg["font_size"] = fs
            atlas, cw, ch = build_atlas(pygame, ramp, fs)
            layout(*screen.get_size())
            changed = True
        for key, lo, hi in (("brightness", 0.1, 3.0), ("glow", 0.0, 3.0), ("black_cutoff", 0, 100)):
            v = num(new.get(key), lo, hi, cfg[key])
            if abs(v - cfg[key]) > 1e-9:
                cfg[key] = v
                changed = True
        h = int(num(new.get("height"), 0, 4320, applied_h))
        if h != applied_h:
            applied_h = h
            if not fullscreen:
                apply_height(h)
            changed = True
        return changed

    def draw(frame):
        cols, rows = layout_state["cols"], layout_state["rows"]
        small = cv2.resize(frame, (cols, rows), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        f = rgb.astype(np.float32)
        gray = (0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]).astype(np.uint8)
        gi = lut[gray]
        mx = np.maximum(f.max(axis=2, keepdims=True), 1.0)
        gi[mx[..., 0] <= cfg["black_cutoff"]] = 0     # (near-)black stays pure black
        col = np.clip(f * (255.0 / mx) ** args.boost, 0, 255).astype(np.uint8)
        img = add_glow(compose_text_image(gi, col, atlas), cfg["glow"])
        if abs(cfg["brightness"] - 1.0) > 1e-3:
            img = cv2.convertScaleAbs(img, alpha=cfg["brightness"])
        surf = pygame.image.frombuffer(img.tobytes(), (cols * cw, rows * ch), "RGB")
        screen.fill((0, 0, 0))
        screen.blit(surf, (layout_state["ox"], layout_state["oy"]))
        pygame.display.flip()

    audio = None
    paused = False
    quit_flag = False
    last_frame = None

    try:
        while not quit_flag:
            if args.audio:
                audio = start_audio(args.path)
            start = time.perf_counter()
            pause_started = 0.0
            frame_idx = 0
            shown = 0
            while True:
                redraw = False
                for ev in pygame.event.get():
                    if ev.type == pygame.QUIT:
                        quit_flag = True
                    elif ev.type == pygame.VIDEORESIZE and not fullscreen:
                        if pygame.version.vernum[0] < 2:
                            screen = pygame.display.set_mode((ev.w, ev.h), pygame.RESIZABLE)
                        else:
                            screen = pygame.display.get_surface()
                        windowed_size = (ev.w, ev.h)
                        layout(ev.w, ev.h)
                        redraw = True
                    elif ev.type == pygame.KEYDOWN:
                        k = ev.key
                        if k == pygame.K_ESCAPE:
                            if fullscreen:
                                toggle_fullscreen()
                                redraw = True
                            else:
                                quit_flag = True
                        elif k == pygame.K_q:
                            quit_flag = True
                        elif k in (pygame.K_f, pygame.K_F11):
                            toggle_fullscreen()
                            redraw = True
                        elif k == pygame.K_SPACE:
                            paused = not paused
                            if paused:
                                pause_started = time.perf_counter()
                            else:
                                start += time.perf_counter() - pause_started
                if quit_flag:
                    break
                if time.perf_counter() - last_poll > 0.4:
                    last_poll = time.perf_counter()
                    if poll_settings():
                        redraw = True
                if redraw and last_frame is not None:
                    draw(last_frame)
                if paused:
                    time.sleep(0.03)
                    continue

                ok, frame = cap.read()
                if not ok:
                    break
                due = frame_idx / src_fps
                now = time.perf_counter() - start
                frame_idx += 1
                if shown / fps > due + 1e-9 and fps < src_fps:
                    continue
                if now - due > 0.1:
                    continue

                last_frame = frame
                draw(frame)
                shown += 1
                delay = due - (time.perf_counter() - start)
                if delay > 0:
                    time.sleep(delay)
            if audio:
                audio.terminate()
            if not args.loop:
                break
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    except KeyboardInterrupt:
        pass
    finally:
        if audio:
            audio.terminate()
        cap.release()
        pygame.quit()


def play_window_safe(args):
    """Under pythonw (no console) errors would vanish: show them in a message box + log file."""
    try:
        play_window(args)
    except KeyboardInterrupt:
        pass
    except BaseException as e:
        if sys.stderr is not None:
            raise
        import traceback
        msg = e.code if isinstance(e, SystemExit) and isinstance(e.code, str) else traceback.format_exc()
        if isinstance(e, SystemExit) and not isinstance(e.code, str):
            return
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "termvideo_error.log"),
                      "w", encoding="utf-8") as fh:
                fh.write(msg)
        except Exception:
            pass
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, str(msg)[-1500:], "termvideo", 0x10)
        except Exception:
            pass


def main():
    p = argparse.ArgumentParser(description="Play video/gif in the terminal in color")
    p.add_argument("path", help="video or gif file")
    p.add_argument("--loop", action="store_true", help="repeat forever")
    p.add_argument("--audio", action="store_true", help="play sound via ffplay (needs ffmpeg)")
    p.add_argument("--fps", type=float, help="limit fps (lower = lighter for the terminal)")
    p.add_argument("--width", type=int, help="force width in columns")
    p.add_argument("--blocks", action="store_true", help="half-block mode instead of characters")
    p.add_argument("--chars", default=DEFAULT_RAMP,
                   help="characters from dark to light (default: a 21-char ramp)")
    p.add_argument("--black-cutoff", type=int,
                   help="pixels this dark (0-255) or darker stay empty instead of getting a symbol (default 16)")
    p.add_argument("--boost", type=float, default=0.6,
                   help="0 = keep real color brightness, 1 = max brightness colors (default 0.6)")
    p.add_argument("--window", action="store_true",
                   help="open a pygame window with small glyphs and glow instead of the terminal")
    p.add_argument("--font-size", type=int, help="window mode: glyph size (smaller = more detail)")
    p.add_argument("--glow", type=float, help="window mode: glow strength, 0 = off")
    p.add_argument("--brightness", type=float, help="window mode: brightness multiplier (1.0 = normal)")
    p.add_argument("--height", type=int, help="window mode: window height in pixels")
    args = p.parse_args()
    if args.window:
        play_window_safe(args)
    else:
        play(args)


if __name__ == "__main__":
    main()
