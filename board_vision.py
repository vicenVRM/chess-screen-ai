"""
Board vision: finds a chess board on the screen and recognizes the piece on every square.

  - detect_board(): finds the board on its own (any 2D board in a web page or app).
  - Eyes: reads the squares. The first time it sees a starting position it learns what
    the pieces look like and saves them to learned_pieces.json, so afterwards it can
    recognize positions from the middle of a game.
"""

import ctypes
import json
import os
import time

# Use real pixel coordinates on scaled displays (125 %, 150 %, ...)
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import chess
import cv2
import mss
import numpy as np

from app_paths import APP_DIR

PIECE_LIBRARY = os.path.join(APP_DIR, "learned_pieces.json")
EMPTY, WHITE, BLACK = 0, 1, 2
TEMPLATE_SIZE = 32
_MSS = getattr(mss, "MSS", None) or mss.mss

# Starting back rank as seen from the bottom of the screen, left to right
BACK_RANK_WHITE_BOTTOM = "RNBQKBNR"
BACK_RANK_BLACK_BOTTOM = "RNBKQBNR"


def split_threshold(values):
    """Threshold that best splits a list of numbers into two groups."""
    v = np.sort(np.asarray(values, float))
    if len(v) < 2 or v[0] == v[-1]:
        return float(v[0]) if len(v) else 0.0
    best, threshold = -1.0, (v[0] + v[-1]) / 2
    for i in range(1, len(v)):
        a, b = v[:i], v[i:]
        separation = len(a) * len(b) * (a.mean() - b.mean()) ** 2
        if separation > best:
            best, threshold = separation, (v[i - 1] + v[i]) / 2
    return float(threshold)


def capture_screen():
    """Screenshot of all monitors. Returns (BGR image, left, top)."""
    with _MSS() as s:
        mon = s.monitors[0]
        img = np.ascontiguousarray(np.asarray(s.grab(mon))[:, :, :3])
    return img, mon["left"], mon["top"]


# ------------------------------------------------------------------ finding the board

def _border_color(img, x, y, size):
    x0, y0, x1, y1 = int(round(x)), int(round(y)), int(round(x + size)), int(round(y + size))
    if x0 < 0 or y0 < 0 or x1 > img.shape[1] or y1 > img.shape[0] or x1 - x0 < 4:
        return None
    sq = img[y0:y1, x0:x1].astype(np.int16)
    b = max(2, int((x1 - x0) * 0.06))
    border = np.concatenate([sq[:b].reshape(-1, 3), sq[-b:].reshape(-1, 3),
                             sq[:, :b].reshape(-1, 3), sq[:, -b:].reshape(-1, 3)])
    return np.median(border, axis=0)


def detect_board(img):
    """Returns (x, y, square_size, even_square_color, odd_square_color) or None."""
    im = img.astype(np.int16)
    dx = np.abs(im[:, 1:] - im[:, :-1]).max(axis=2)
    dy = np.abs(im[1:, :] - im[:-1, :]).max(axis=2)
    flat = np.zeros(img.shape[:2], np.uint8)
    flat[:-1, :-1] = (dx[:-1, :] <= 4) & (dy[:, :-1] <= 4)
    _, _, stats, _ = cv2.connectedComponentsWithStats(flat, connectivity=4)
    x, y, w, h, area = stats.T.astype(float)
    w1, h1 = w + 1, h + 1
    ok = ((w1 >= 16) & (w1 <= 400) & (np.abs(w1 - h1) <= np.maximum(2, 0.08 * w1))
          & (area >= 0.6 * w * h))
    ok[0] = False
    candidates = np.nonzero(ok)[0]
    if len(candidates) < 4:
        return None

    # Candidate squares: same size and aligned on a grid
    best_group = []
    for i in candidates:
        s = w1[i]
        others = candidates[np.abs(w1[candidates] - s) <= max(2, s * 0.05)]
        kx = (x[others] - x[i]) / s
        ky = (y[others] - y[i]) / s
        aligned = others[(np.abs(kx - np.round(kx)) < 0.12) & (np.abs(ky - np.round(ky)) < 0.12)
                         & (np.abs(kx) <= 7.5) & (np.abs(ky) <= 7.5)]
        if len(aligned) > len(best_group):
            best_group = aligned
    if len(best_group) < 4:
        return None

    g = best_group
    ref = g[0]
    s = float(np.median(w1[g]))
    kx = np.round((x[g] - x[ref]) / s)
    ky = np.round((y[g] - y[ref]) / s)
    slopes = []
    if kx.max() > kx.min():
        sx, x0 = np.polyfit(kx, x[g], 1)
        slopes.append(sx)
    else:
        x0 = x[ref]
    if ky.max() > ky.min():
        sy, y0 = np.polyfit(ky, y[g], 1)
        slopes.append(sy)
    else:
        y0 = y[ref]
    if slopes:
        s = float(np.mean(slopes))
    if kx.max() > kx.min():
        x0 = float(np.mean(x[g] - kx * s))
    if ky.max() > ky.min():
        y0 = float(np.mean(y[g] - ky * s))

    # Light and dark square colors
    colors = [_border_color(img, x[j], y[j], s) for j in g]
    colors = np.array([c for c in colors if c is not None])
    if len(colors) < 4:
        return None
    lum = colors.mean(axis=1)
    cut = split_threshold(lum)
    lights, darks = colors[lum > cut], colors[lum <= cut]
    if len(lights) == 0 or len(darks) == 0:
        return None
    light, dark = np.median(lights, axis=0), np.median(darks, axis=0)

    # Try where the 8x8 board that contains those squares starts
    best = None
    kxmin, kxmax, kymin, kymax = int(kx.min()), int(kx.max()), int(ky.min()), int(ky.max())
    cache = {}
    for cs in range(kxmax - 7, kxmin + 1):
        for rs in range(kymax - 7, kymin + 1):
            # normally the top-left square is light; both options are tried
            for even, odd in ((light, dark), (dark, light)):
                score = 0.0
                for r in range(8):
                    for c in range(8):
                        key = (cs + c, rs + r)
                        if key not in cache:
                            cache[key] = _border_color(img, x0 + key[0] * s, y0 + key[1] * s, s)
                        col = cache[key]
                        if col is None:
                            score -= 3
                            continue
                        expected = even if (r + c) % 2 == 0 else odd
                        if np.abs(col - expected).max() <= 30:
                            score += 1
                if even is light:
                    score += 0.5   # tie-break in favor of the usual rule
                if best is None or score > best[0]:
                    best = (score, cs, rs, even, odd)
    if best is None or best[0] < 44:
        return None
    _, cs, rs, even, odd = best
    return x0 + cs * s, y0 + rs * s, s, even, odd


# ------------------------------------------------------------------ reading the squares

class Eyes:
    def __init__(self, x, y, size, light=None, dark=None):
        self.x, self.y, self.size = float(x), float(y), float(size)
        self.light, self.dark = light, dark   # colors of even / odd squares
        self.sct = _MSS()
        self.occupied_threshold = 0.06
        self.color_threshold = 120.0
        self.templates = None   # {"P": vector, "p": vector, ...}

    # --- capture
    def capture(self):
        side = int(round(self.size * 8))
        img = self.sct.grab({"left": int(round(self.x)), "top": int(round(self.y)), "width": side, "height": side})
        return np.asarray(img)[:, :, :3].astype(np.int16)

    def squares(self, img):
        s = self.size
        for r in range(8):
            for c in range(8):
                yield r, c, img[int(round(r * s)):int(round((r + 1) * s)), int(round(c * s)):int(round((c + 1) * s))]

    def measure(self, img=None):
        """Per square: how much is covered by a piece, piece brightness, silhouette, background color."""
        if img is None:
            img = self.capture()
        occupancy, brightness = np.zeros((8, 8)), np.zeros((8, 8))
        silhouette = np.zeros((8, 8, TEMPLATE_SIZE * TEMPLATE_SIZE))
        background = np.zeros((8, 8, 3))
        for r, c, sq in self.squares(img):
            h, w = sq.shape[:2]
            b = max(2, int(min(h, w) * 0.06))
            border = np.concatenate([sq[:b].reshape(-1, 3), sq[-b:].reshape(-1, 3),
                                     sq[:, :b].reshape(-1, 3), sq[:, -b:].reshape(-1, 3)])
            bg = np.median(border, axis=0)
            background[r, c] = bg
            m2 = int(min(h, w) * 0.03)
            inner = sq[m2:h - m2, m2:w - m2]
            different = (np.abs(inner - bg).max(axis=2) > 40).astype(np.uint8)
            # filled silhouette: the piece outline plus everything inside it
            filled = np.zeros_like(different)
            if different.mean() > 0.01:
                closed = cv2.morphologyEx(different, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
                contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                minimum = inner.shape[0] * inner.shape[1] * 0.01
                big = [k for k in contours if cv2.contourArea(k) > minimum]
                cv2.drawContours(filled, big, -1, 1, thickness=cv2.FILLED)
            hh, ww = filled.shape
            m = int(min(hh, ww) * 0.10)
            occupancy[r, c] = filled[m:hh - m, m:ww - m].mean()
            if filled.sum() > 10:
                gray = inner.mean(axis=2)
                brightness[r, c] = float(gray[filled > 0].mean())
            silhouette[r, c] = cv2.resize(filled.astype(np.float32), (TEMPLATE_SIZE, TEMPLATE_SIZE),
                                          interpolation=cv2.INTER_AREA).ravel()
        return occupancy, brightness, silhouette, background

    def adjust_thresholds(self, occupancy, brightness):
        self.occupied_threshold = max(0.03, split_threshold(occupancy.ravel()))
        occupied = brightness[occupancy > self.occupied_threshold]
        if len(occupied) >= 2:
            self.color_threshold = split_threshold(occupied)

    def grid(self, img=None):
        occupancy, brightness, _, _ = self.measure(img)
        return self.grid_from(occupancy, brightness)

    def grid_from(self, occupancy, brightness):
        g = np.full((8, 8), EMPTY)
        has_piece = occupancy > self.occupied_threshold
        g[has_piece] = BLACK
        g[has_piece & (brightness > self.color_threshold)] = WHITE
        return g

    def stable_grid(self):
        """Reads twice in a row so animations don't confuse it."""
        a = self.grid()
        while True:
            time.sleep(0.15)
            b = self.grid()
            if (a == b).all():
                return a
            a = b

    # --- pieces
    @staticmethod
    def is_starting_position(g):
        full_rows = all((g[r] != EMPTY).all() for r in (0, 1, 6, 7))
        empty_middle = (g[2:6] == EMPTY).all()
        top = set(g[[0, 1]].ravel())
        bottom = set(g[[6, 7]].ravel())
        return full_rows and empty_middle and len(top) == 1 and len(bottom) == 1 and top != bottom

    def learn_from_start(self, g, silhouette, bottom_color):
        back_rank = BACK_RANK_WHITE_BOTTOM if bottom_color == chess.WHITE else BACK_RANK_BLACK_BOTTOM
        samples = {}
        for r in range(8):
            for c in range(8):
                if r in (1, 6):
                    kind = "P"
                elif r in (0, 7):
                    kind = back_rank[c]
                else:
                    continue
                symbol = kind if g[r, c] == WHITE else kind.lower()
                samples.setdefault(symbol, []).append(silhouette[r, c])
        self.templates = {k: np.mean(v, axis=0) for k, v in samples.items()}
        self._save()

    def _save(self):
        library = _read_library()
        entry = {"light": list(map(float, self.light)) if self.light is not None else None,
                 "dark": list(map(float, self.dark)) if self.dark is not None else None,
                 "templates": {k: v.round(3).tolist() for k, v in self.templates.items()}}
        # replace an entry with the same board colors
        library = [e for e in library if not (e.get("light") and entry["light"]
                   and np.abs(np.array(e["light"]) - entry["light"]).max() < 12
                   and np.abs(np.array(e["dark"]) - entry["dark"]).max() < 12)]
        library.append(entry)
        try:
            with open(PIECE_LIBRARY, "w") as f:
                json.dump(library, f)
        except OSError:
            pass

    def classify(self, g, silhouette, templates):
        """Returns {(row, col): 'P'/'n'/...} and the mean distance."""
        result, distances = {}, []
        for r in range(8):
            for c in range(8):
                if g[r, c] == EMPTY:
                    continue
                options = [k for k in templates if k.isupper() == (g[r, c] == WHITE)]
                d = {k: np.abs(silhouette[r, c] - templates[k]).mean() for k in options}
                best = min(d, key=d.get)
                result[(r, c)] = best
                distances.append(d[best])
        return result, float(np.mean(distances)) if distances else 0.0

    def recognize(self, g, silhouette):
        """Tries every learned piece set and uses the one that fits best."""
        candidates = [self.templates] if self.templates else []
        for e in _read_library():
            candidates.append({k: np.array(v) for k, v in e["templates"].items()})
        best = None
        for t in candidates:
            if len(t) < 12:
                continue
            result, d = self.classify(g, silhouette, t)
            if best is None or d < best[1]:
                best = (result, d, t)
        if best is None:
            return None, None
        self.templates = best[2]
        return best[0], best[1]

    def piece_at(self, r, c, silhouette, is_white):
        if not self.templates:
            return None
        options = [k for k in self.templates if k.isupper() == is_white]
        d = {k: np.abs(silhouette[r, c] - self.templates[k]).mean() for k in options}
        return min(d, key=d.get)

    def highlighted_squares(self, background):
        """Squares whose color differs from normal (the last move is usually marked like this)."""
        if self.light is None:
            return []
        result = []
        for r in range(8):
            for c in range(8):
                expected = self.light if (r + c) % 2 == 0 else self.dark
                if np.abs(background[r, c] - expected).max() > 30:
                    result.append((r, c))
        return result


class VisionError(Exception):
    pass


def read_position(eyes, img=None, bottom_color=None, turn=None):
    """Reads the whole position from the screen.
    Returns (board, bottom_color, turn_is_certain)."""
    occupancy, brightness, silhouette, background = eyes.measure(img)
    eyes.adjust_thresholds(occupancy, brightness)
    g = eyes.grid_from(occupancy, brightness)
    if bottom_color is None:
        bottom_color = color_at_bottom(g)
    if eyes.is_starting_position(g):
        eyes.learn_from_start(g, silhouette, bottom_color)
        return chess.Board(), bottom_color, True

    pieces, distance = eyes.recognize(g, silhouette)
    if pieces is None:
        raise VisionError("I don't know these pieces yet. Open a new game (starting position) "
                          "once with this same board so I can learn them.")
    if distance > 0.12:
        print(f"Warning: the pieces don't look much like the ones I learned (difference {distance:.2f}).")

    certain = turn is not None
    if turn is None:
        # the last move is usually marked: the piece on a marked square is the one that moved
        marked = [rc for rc in eyes.highlighted_squares(background) if g[rc] != EMPTY]
        if len(marked) == 1:
            turn = chess.BLACK if g[marked[0]] == WHITE else chess.WHITE
            certain = True
        else:
            turn = bottom_color
    board = build_position(pieces, bottom_color, turn)
    if board.was_into_check():      # the side not to move is in check: the turn was the other way
        board.turn = not board.turn
        certain = True
    return board, bottom_color, certain


def _read_library():
    if not os.path.exists(PIECE_LIBRARY):
        return []
    try:
        with open(PIECE_LIBRARY) as f:
            return json.load(f)
    except Exception:
        return []


# ------------------------------------------------------------------ board <-> screen

def cell_of(square, bottom_color):
    file, rank = chess.square_file(square), chess.square_rank(square)
    if bottom_color == chess.WHITE:
        return 7 - rank, file
    return rank, 7 - file


def square_of(r, c, bottom_color):
    if bottom_color == chess.WHITE:
        return chess.square(c, 7 - r)
    return chess.square(7 - c, r)


def grid_of(board, bottom_color):
    g = np.full((8, 8), EMPTY)
    for sq, piece in board.piece_map().items():
        r, c = cell_of(sq, bottom_color)
        g[r, c] = WHITE if piece.color == chess.WHITE else BLACK
    return g


def color_at_bottom(g):
    white_rows = [r for r in range(8) for c in range(8) if g[r, c] == WHITE]
    black_rows = [r for r in range(8) for c in range(8) if g[r, c] == BLACK]
    if not white_rows or not black_rows:
        return chess.WHITE
    return chess.WHITE if np.mean(white_rows) > np.mean(black_rows) else chess.BLACK


def build_position(pieces, bottom_color, turn):
    board = chess.Board(None)
    for (r, c), symbol in pieces.items():
        board.set_piece_at(square_of(r, c, bottom_color), chess.Piece.from_symbol(symbol))
    board.turn = turn
    castling = ""
    if board.piece_at(chess.E1) == chess.Piece.from_symbol("K"):
        if board.piece_at(chess.H1) == chess.Piece.from_symbol("R"): castling += "K"
        if board.piece_at(chess.A1) == chess.Piece.from_symbol("R"): castling += "Q"
    if board.piece_at(chess.E8) == chess.Piece.from_symbol("k"):
        if board.piece_at(chess.H8) == chess.Piece.from_symbol("r"): castling += "k"
        if board.piece_at(chess.A8) == chess.Piece.from_symbol("r"): castling += "q"
    board.set_castling_fen(castling or "-")
    return board
