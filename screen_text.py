"""
Reads text from the screen with the OCR built into Windows (nothing extra to install)
and finds buttons such as "Play again", "Rematch" or "New game".
"""

import asyncio
import ctypes
import difflib
import os
import unicodedata
from ctypes import wintypes

import numpy as np

import board_vision as bv   # also makes the process use real pixel coordinates (DPI)

DEFAULT_BUTTON_TEXTS = ("Play again, Rematch, New game, Play again?, "
                        "Jugar de nuevo, Volver a jugar, Jugar otra vez, Revancha, Nueva partida")

user32 = ctypes.windll.user32
_engines = None


def _normalize(text):
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")   # drop accents
    return " ".join("".join(c if c.isalnum() else " " for c in text).split())


def _create_engines():
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine
    engines = []
    available = {l.language_tag for l in OcrEngine.available_recognizer_languages}
    english = next((t for t in available if t.lower().startswith("en")), None)
    spanish = next((t for t in available if t.lower().startswith("es")), None)
    for tag in (english, spanish):   # one reader per language, when installed
        if not tag:
            continue
        try:
            e = OcrEngine.try_create_from_language(Language(tag))
            if e:
                engines.append(e)
        except Exception:
            pass
    if not engines:
        e = OcrEngine.try_create_from_user_profile_languages()
        if e:
            engines.append(e)
    return engines


def available():
    global _engines
    try:
        if _engines is None:
            _engines = _create_engines()
        return bool(_engines)
    except Exception:
        return False


async def _read_async(img_bgr):
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter
    h, w = img_bgr.shape[:2]
    bgra = np.dstack([img_bgr[:, :, :3].astype(np.uint8), np.full((h, w), 255, np.uint8)])
    writer = DataWriter()
    writer.write_bytes(bgra.tobytes())
    bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                    w, h, BitmapAlphaMode.PREMULTIPLIED)
    lines = []
    for engine in _engines:
        result = await engine.recognize_async(bitmap)
        for line in result.lines:
            rects = [word.bounding_rect for word in line.words]
            if not rects:
                continue
            x1 = min(r.x for r in rects)
            y1 = min(r.y for r in rects)
            x2 = max(r.x + r.width for r in rects)
            y2 = max(r.y + r.height for r in rects)
            lines.append((line.text, (x1, y1, x2, y2)))
    return lines


def read(region=None):
    """Reads the text on the screen (or inside region=(x, y, width, height)).
    Returns [(text, (x1, y1, x2, y2) in screen coordinates)]."""
    if not available():
        return []
    img, left, top = bv.capture_screen()
    # cover our own windows: they contain the very texts we are looking for
    for (a, b, c, d) in _own_windows():
        img[max(0, b - top):max(0, d - top), max(0, a - left):max(0, c - left)] = 0
    ox, oy = left, top
    if region:
        x, y, w, h = [int(v) for v in region]
        x0, y0 = max(0, x - left), max(0, y - top)
        img = img[y0:y0 + h, x0:x0 + w]
        ox, oy = left + x0, top + y0
    if img.size == 0:
        return []
    # the OCR reads small text better when the image is bigger
    scale = 1.0
    if max(img.shape[:2]) < 1600:
        import cv2
        scale = 2.0
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    lines = asyncio.run(_read_async(img))
    return [(t, (ox + a / scale, oy + b / scale, ox + c / scale, oy + d / scale)) for t, (a, b, c, d) in lines]


def find_buttons(texts=DEFAULT_BUTTON_TEXTS, region=None):
    """Finds the given texts (comma separated) on the screen.
    Returns [(x, y, text_found, n)] sorted by priority: n is the position in the list of
    the text that matched (the first one in the list is preferred)."""
    wanted = [_normalize(t) for t in texts.split(",") if _normalize(t)]
    found, seen = [], set()
    for text, (x1, y1, x2, y2) in read(region):
        t = _normalize(text)
        for n, w in enumerate(wanted):
            if _matches(w, t):
                cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
                key = (n, int(cx // 20), int(cy // 20))
                if key not in seen:   # both OCR languages read the same text
                    seen.add(key)
                    found.append((cx, cy, text, n))
                break
    found.sort(key=lambda e: e[3])
    return found


def _matches(wanted, text):
    """Does the text contain what we want? Accepts small OCR mistakes
    (for example 'lay agan' instead of 'play again')."""
    if wanted in text:
        return True
    pw, pt = wanted.split(), text.split()
    if not pt:
        return False
    for length in {len(pw) - 1, len(pw), len(pw) + 1}:
        if length < 1:
            continue
        for i in range(0, max(1, len(pt) - length + 1)):
            chunk = " ".join(pt[i:i + length])
            if difflib.SequenceMatcher(None, wanted, chunk).ratio() >= 0.8:
                return True
    return False


def find_button(texts=DEFAULT_BUTTON_TEXTS, region=None):
    found = find_buttons(texts, region)
    return found[0] if found else None


def signature(button):
    """Identifies a button by which wanted text matched and its approximate place
    (not by the exact text: the OCR sometimes mixes up letters)."""
    x, y, _text, n = button
    return n, int(x // 60), int(y // 60)


def _own_windows():
    """Rectangles (left, top, right, bottom) of this program's visible windows."""
    own_pid = os.getpid()
    rects = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def check(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == own_pid:
                r = wintypes.RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(r)):
                    rects.append((r.left, r.top, r.right, r.bottom))
        return True

    user32.EnumWindows(check, 0)
    return rects


def window_region_at(x, y):
    """Rectangle (x, y, width, height) of the window at point (x, y)."""
    hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    if not hwnd:
        return None
    root = user32.GetAncestor(hwnd, 2)
    r = wintypes.RECT()
    if not user32.GetWindowRect(root, ctypes.byref(r)):
        return None
    return r.left, r.top, r.right - r.left, r.bottom - r.top
