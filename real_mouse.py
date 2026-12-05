"""
"Real" mouse for Windows: uses SendInput, the same signal a physical mouse sends.

pyautogui moves the cursor with SetCursorPos (it "teleports" it), and games such as
Roblox never notice that movement: they think the mouse is still where it was, so the
clicks do nothing. Here the mouse glides with real movement events.
"""

import ctypes
import time
from ctypes import wintypes

import pyautogui

user32 = ctypes.windll.user32

INPUT_MOUSE = 0
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79
GA_ROOT = 2


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG))]


class _UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("padding", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _UNION)]


def _send(flags, dx=0, dy=0):
    event = INPUT(type=INPUT_MOUSE)
    event.u.mi = MOUSEINPUT(dx, dy, 0, flags, 0, None)
    user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT))


def _absolute(x, y):
    """Screen coordinates -> the 0..65535 scale of the whole virtual desktop."""
    vx, vy = user32.GetSystemMetrics(SM_XVIRTUALSCREEN), user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw, vh = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN), user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    return int(round((x - vx) * 65535 / max(1, vw - 1))), int(round((y - vy) * 65535 / max(1, vh - 1)))


def position():
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def _emergency_stop():
    """If the user moved the mouse into a screen corner, stop."""
    pyautogui.failSafeCheck()


def move(x, y, duration=0.0):
    """Glides the mouse to (x, y) with real movement events."""
    _emergency_stop()
    x0, y0 = position()
    steps = max(1, int(duration / 0.01))
    for i in range(1, steps + 1):
        t = i / steps
        t = t * t * (3 - 2 * t)   # ease in and out, like a hand
        ax, ay = _absolute(x0 + (x - x0) * t, y0 + (y - y0) * t)
        _send(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, ax, ay)
        if steps > 1:
            time.sleep(duration / steps)
    # a tiny relative "wiggle": many games only read the mouse when it moves
    _send(MOUSEEVENTF_MOVE, 1, 0)
    time.sleep(0.01)
    _send(MOUSEEVENTF_MOVE, -1, 0)


def press():
    _send(MOUSEEVENTF_LEFTDOWN)


def release():
    _send(MOUSEEVENTF_LEFTUP)


def click(x, y, move_time=0.1, hold=0.06):
    move(x, y, move_time)
    time.sleep(0.03)
    press()
    time.sleep(hold)
    release()


def drag(x1, y1, x2, y2, move_time=0.1, hold=0.06):
    move(x1, y1, move_time)
    time.sleep(0.03)
    press()
    time.sleep(hold)
    move(x2, y2, max(0.12, move_time))   # always glide while dragging
    time.sleep(hold)
    release()


def focus_window_at(x, y):
    """Brings the window under point (x, y) to the front (for example Roblox).
    Does nothing if it is already in front."""
    hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    if not hwnd:
        return
    root = user32.GetAncestor(hwnd, GA_ROOT)
    if root and user32.GetForegroundWindow() != root:
        # known trick: a released Alt key allows changing the foreground window
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(root)
        time.sleep(0.15)
