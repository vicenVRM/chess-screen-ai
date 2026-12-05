"""
Chess Screen AI, automatic player: looks at the screen, finds the board,
recognizes the pieces and plays against the bot you have open.

  - Eyes:  board_vision.py finds the board and recognizes every piece.
  - Brain: the chess AI picks the move (and keeps thinking while the rival thinks).
  - Hands: moves the mouse and clicks.

Used from the window (app.py / Chess Screen AI.exe) or from the console:
  python screen_player.py [--time 2] [--turn ai|rival] [--read-only] [--series]

TO STOP IT: Stop button, move the mouse into a screen corner, or Ctrl+C.
"""

import argparse
import sys
import threading
import time
from dataclasses import dataclass

import chess
import chess.engine
import pyautogui

import board_vision as bv
import real_mouse
import screen_text
from chess_ai import AI_NAME, find_engine, open_ai, save_pgn

pyautogui.FAILSAFE = True   # mouse into a corner = stop
pyautogui.PAUSE = 0.05

# How the mouse moves. If a game doesn't register the clicks, use a slower one.
#   move: seconds the mouse takes to reach the square
#   hold: seconds the button stays pressed on each click
#   pause: seconds between picking the piece and picking the target square
SPEEDS = {
    "Fast":      {"move": 0.0,  "hold": 0.02, "pause": 0.10},
    "Normal":    {"move": 0.15, "hold": 0.06, "pause": 0.25},
    "Slow":      {"move": 0.35, "hold": 0.12, "pause": 0.50},
    "Very slow": {"move": 0.60, "hold": 0.20, "pause": 0.90},
}
DEFAULT_SPEED = "Normal"

MOVE_STYLES = {"Click and click": "click", "Drag": "drag"}
DEFAULT_MOVE_STYLE = "Click and click"


@dataclass
class Options:
    speed: str = DEFAULT_SPEED            # mouse speed (see SPEEDS)
    move_style: str = DEFAULT_MOVE_STYLE  # "Click and click" or "Drag"
    series: bool = False                  # when a game ends, press "Play again" and keep playing
    button_texts: str = screen_text.DEFAULT_BUTTON_TEXTS   # button texts, comma separated
    think_ahead: bool = True              # think about replies while the rival thinks
    time: float = 1.0                     # seconds the AI thinks per move
    turn: str | None = None               # None (automatic), "ai" or "rival"
    color: str | None = None              # None (automatic), "white" or "black"
    read_only: bool = False
    delay: float = 3.0


class Stopped(Exception):
    pass


# Messages the player sends (to the window or the console):
#   ("status", text)          what it is doing right now
#   ("info", {key: value})    data: color, board, evaluation, move number...
#   ("move", text)            a move that was played (AI or rival)
#   ("scenarios", [texts])    rival moves it is thinking about ahead of time
#   ("log", text)             other messages
#   ("end", text)             finished


def console_messages(kind, data):
    if kind == "info":
        return
    if kind == "scenarios":
        print("     Scenarios: " + " | ".join(s.split("(")[0].strip() for s in data), flush=True)
        return
    prefix = {"status": ">> ", "end": "\n"}.get(kind, "")
    print(f"{prefix}{data}", flush=True)


# ------------------------------------------------------------------ parts

def find_board(say, stop, attempts=20):
    for i in range(attempts):
        if stop.is_set():
            raise Stopped()
        img, left, top = bv.capture_screen()
        r = bv.detect_board(img)
        if r:
            x, y, s, light, dark = r
            return bv.Eyes(x + left, y + top, s, light, dark)
        if i == 0:
            say("status", "Looking for the board on the screen...")
            say("log", "Make sure it is fully visible with nothing on top of it.")
        time.sleep(1)
    return None


def center(eyes, square, bottom):
    r, c = bv.cell_of(square, bottom)
    return eyes.x + (c + 0.5) * eyes.size, eyes.y + (r + 0.5) * eyes.size


def click(x, y, sp):
    real_mouse.click(x, y, sp["move"], sp["hold"])


def make_move(eyes, move, bottom, speed=DEFAULT_SPEED, style=DEFAULT_MOVE_STYLE):
    sp = SPEEDS.get(speed, SPEEDS[DEFAULT_SPEED])
    x1, y1 = center(eyes, move.from_square, bottom)
    x2, y2 = center(eyes, move.to_square, bottom)
    real_mouse.focus_window_at(x1, y1)   # make sure the game window (e.g. Roblox) is in front
    if MOVE_STYLES.get(style) == "drag":
        real_mouse.drag(x1, y1, x2, y2, sp["move"], sp["hold"])
    else:
        click(x1, y1, sp)
        time.sleep(sp["pause"])
        click(x2, y2, sp)
    if move.promotion:
        time.sleep(max(0.4, sp["pause"]))
        click(x2, y2, sp)   # in almost every game the queen appears on that square
    # move the mouse off the board so it doesn't cover anything
    real_mouse.move(eyes.x + eyes.size * 8 + 40, eyes.y + eyes.size * 4, sp["move"])


def detect_rival_move(board, grid, bottom):
    """Tries the legal moves and picks the one that matches the screen."""
    current_err = int((bv.grid_of(board, bottom) != grid).sum())
    if current_err == 0:
        return None
    best, best_err = None, 99
    for move in board.legal_moves:
        if move.promotion and move.promotion != chess.QUEEN:
            continue
        board.push(move)
        err = int((bv.grid_of(board, bottom) != grid).sum())
        board.pop()
        if err < best_err:
            best, best_err = move, err
    if best_err <= 1 and best_err < current_err:
        return best
    return None


def promotion_piece(eyes, move, bottom):
    """If the rival promoted, looks at which piece it chose."""
    _, _, silhouette, _ = eyes.measure()
    r, c = bv.cell_of(move.to_square, bottom)
    symbol = eyes.piece_at(r, c, silhouette, is_white=(move.to_square >= chess.A8))
    if symbol and symbol.upper() in "QRBN":
        return chess.Move(move.from_square, move.to_square, chess.Piece.from_symbol(symbol).piece_type)
    return move


def choose_move(ai, board, opts, lines=None, seconds=None):
    """Returns (move, info). If 'lines' was already thought out ahead of time, it is instant."""
    if lines is not None:
        return lines[0]["pv"][0], lines[0]
    limit = chess.engine.Limit(time=seconds if seconds is not None else opts.time)
    result = ai.play(board, limit, info=chess.engine.INFO_ALL)
    return result.move, result.info


def evaluation_text(info, ai_color):
    score = info.get("score")
    if score is None:
        return "?"
    p = score.pov(ai_color)
    if p.is_mate():
        return f"Mate in {p.mate()}" if p.mate() > 0 else f"Gets mated in {-p.mate()}"
    return f"{p.score() / 100:+.2f}"


# ------------------------------------------------------------------ thinking ahead

def position_key(board):
    """Identifies a position (ignoring the move counters)."""
    return " ".join(board.fen().split()[:4])


class Ponderer:
    """While the rival thinks, it imagines the rival's most likely moves and gets the
    best reply to each one ready.

    It uses the AI's own brain (never at the same time): that way, even if a reply was
    not fully thought out, the AI remembers what it already analyzed and finishes much faster."""

    CANDIDATES = 5   # how many rival moves it imagines

    def __init__(self, engine, opts, ai_color, say):
        self.engine = engine
        self.opts, self.ai_color, self.say = opts, ai_color, say
        self.cache = {}
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.thread = None
        self.hits = 0
        self.turns = 0

    def start(self, board):
        """Starts thinking about 'board' (the rival is to move)."""
        self.stop()
        self.cancel = threading.Event()
        self.thread = threading.Thread(target=self._think, args=(board.copy(), self.cancel), daemon=True)
        self.thread.start()

    def stop(self):
        if self.thread and self.thread.is_alive():
            self.cancel.set()
            self.thread.join(timeout=3)

    def lookup(self, board):
        """Returns (lines, seconds_thought) if this position was foreseen, else (None, 0)."""
        with self.lock:
            saved = self.cache.pop(position_key(board), None)
            self.cache.clear()
        self.turns += 1
        if saved:
            self.hits += 1
        self.say("info", {"foreseen": f"{self.hits} of {self.turns}"})
        return saved if saved else (None, 0.0)

    def close(self):
        self.stop()

    def _analyse(self, board, seconds, multipv, cancel):
        with self.engine.analysis(board, chess.engine.Limit(time=seconds), multipv=multipv) as an:
            for _ in an:
                if cancel.is_set():
                    an.stop()
                    return None
            an.wait()
            return an.multipv if not cancel.is_set() else None

    def _think(self, board, cancel):
        try:
            with self.lock:
                self.cache.clear()
            rival = self._analyse(board, 0.1, self.CANDIDATES, cancel)
            if not rival:
                return
            moves = [l["pv"][0] for l in rival if l.get("pv")]
            scenarios = {}
            t = self.opts.time
            # Order: 1) a quick pass over all of them (something ready right away); 2) the rival's
            # most likely move fully thought out (to reply instantly); 3) complete the rest;
            # 4) go deeper on everything while the rival keeps thinking.
            plan = ([(m, 0.12) for m in moves] + [(moves[0], t)]
                    + [(m, t) for m in moves[1:]] + [(m, t * 2.5) for m in moves])
            done = {}
            for m, seconds in plan:
                if cancel.is_set():
                    return
                if done.get(m, 0) >= seconds:
                    continue
                after = board.copy()
                after.push(m)
                if after.is_game_over():
                    continue
                lines = self._analyse(after, seconds, 1, cancel)
                if not lines or not lines[0].get("pv"):
                    return
                done[m] = seconds
                with self.lock:
                    self.cache[position_key(after)] = (lines, seconds)
                reply = after.san(lines[0]["pv"][0])
                scenarios[m] = (f"If {board.san(m):7s} → I play {reply:7s} "
                                f"({evaluation_text(lines[0], self.ai_color)})")
                self.say("scenarios", [scenarios[j] for j in moves if j in scenarios])
        except Exception as e:
            self.say("log", f"Thinking ahead failed: {e}")


def wait_or_stop(stop, seconds):
    if stop.wait(seconds):
        raise Stopped()


# ------------------------------------------------------------------ one game

def play_game(opts: Options, say=console_messages, stop: threading.Event | None = None,
              session: dict | None = None):
    """Plays one full game. Returns a text with the result.
    session["outcome"] ends up as "win", "loss", "draw", "ended" or None."""
    stop = stop or threading.Event()
    session = session if session is not None else {}
    session["outcome"] = None
    ai = None
    ponderer = None
    try:
        say("status", f"Starting in {opts.delay:.0f} seconds: keep the board visible")
        wait_or_stop(stop, opts.delay)

        eyes = find_board(say, stop)
        if not eyes:
            return _end(say, "I couldn't find a chess board on the screen.")
        say("info", {"board": f"({eyes.x:.0f}, {eyes.y:.0f}), {eyes.size:.0f} px squares"})
        session["center"] = (eyes.x + eyes.size * 4, eyes.y + eyes.size * 4)
        session["size"] = eyes.size
        last_ocr = time.time()
        if opts.series:
            # remember the buttons already visible at the start (they don't mean the game ended)
            session["previous_buttons"] = {screen_text.signature(b) for b in buttons_in_game(opts, session)}
        say("status", "Board found. Recognizing the pieces...")

        color = {"white": chess.WHITE, "black": chess.BLACK}.get(opts.color)
        try:
            board, bottom, certain = bv.read_position(eyes, bottom_color=color)
        except bv.VisionError as e:
            return _end(say, str(e))
        # between games in a series: wait until the new game really starts
        if session.get("only_from_start"):
            deadline = time.time() + 60
            while not near_start(board):
                if time.time() > deadline:
                    return _end(say, "No new game started.")
                say("status", "Waiting for the new game to start...")
                wait_or_stop(stop, 1)
                try:
                    board, bottom, certain = bv.read_position(eyes, bottom_color=color)
                except bv.VisionError:
                    pass
        if opts.turn:
            board.turn = bottom if opts.turn == "ai" else (not bottom)
            certain = True
        ai_color = bottom
        say("info", {"color": "White" if ai_color == chess.WHITE else "Black"})
        say("log", f"Position I see:\n{board}\nFEN: {board.fen()}")
        if not certain:
            say("log", "I'm not sure whose turn it is; I'll assume it's the AI's.")
        if opts.read_only:
            return _end(say, "Reading finished.")
        if not board.is_valid():
            return _end(say, "The position I read is not valid; try again with the board fully visible.")

        say("status", "Getting the AI ready...")
        ai = open_ai(find_engine())
        if opts.think_ahead:
            ponderer = Ponderer(ai, opts, ai_color, say)
            if board.turn != ai_color:
                ponderer.start(board)
        last_change = time.time()
        retries = 0

        while not board.is_game_over(claim_draw=True):
            if stop.is_set():
                raise Stopped()
            num = f"{board.fullmove_number}{'.' if board.turn == chess.WHITE else '...'}"
            say("info", {"move_number": board.fullmove_number})

            if board.turn == ai_color:
                ready, thought = ponderer.lookup(board) if ponderer else (None, 0.0)
                if ready and thought >= opts.time * 0.9:
                    say("status", "I had already thought about this! Replying instantly")
                    move, info = choose_move(ai, board, opts, ready)
                elif ready:
                    # it had started thinking about it: it only needs a little more
                    rest = max(0.15, opts.time - thought)
                    say("status", f"I had almost thought it through: finishing in {rest:.1f} s")
                    move, info = choose_move(ai, board, opts, seconds=rest)
                else:
                    say("status", "Thinking about the best move...")
                    move, info = choose_move(ai, board, opts)
                if move.promotion:
                    move = chess.Move(move.from_square, move.to_square, chess.QUEEN)
                san = board.san(move)
                say("info", {"evaluation": evaluation_text(info, ai_color)})
                say("status", f"Moving: {san}")
                after = board.copy()
                after.push(move)
                pondering = ponderer is not None and not after.is_game_over()
                if pondering:
                    ponderer.start(after)   # start thinking now, while the mouse is moving
                make_move(eyes, move, bottom, opts.speed, opts.move_style)
                say("move", f"{num} {san}   (AI)")
                board.push(move)
                last_change = time.time()
                retries = 0
                say("status", "Waiting for the rival (thinking about its possible moves)..." if pondering
                    else "Waiting for the rival's move...")
                continue

            grid = eyes.stable_grid()
            move = detect_rival_move(board, grid, bottom)
            if move:
                if move.promotion:
                    move = promotion_piece(eyes, move, bottom)
                if ponderer:
                    ponderer.stop()
                say("move", f"{num} {board.san(move)}   (rival)")
                board.push(move)
                last_change = time.time()
                continue

            waiting = time.time() - last_change

            # did the game end some other way (the rival resigned, time ran out...)?
            if opts.series and waiting > 6 and time.time() - last_ocr > 4:
                last_ocr = time.time()
                if play_again_button(opts, session):
                    session["outcome"] = "ended"
                    return _end(say, "The game ended (the play again button appeared).")

            if waiting > 3 and board.move_stack and retries < 3:
                ours = board.pop()
                if (bv.grid_of(board, bottom) == grid).all():
                    retries += 1
                    # when repeating, use a slower speed than the chosen one
                    names = list(SPEEDS)
                    i = names.index(opts.speed) if opts.speed in names else 1
                    slower = names[min(i + retries, len(names) - 1)]
                    say("log", f"The move didn't register; repeating it at '{slower}' speed.")
                    make_move(eyes, ours, bottom, slower, opts.move_style)
                    last_change = time.time()
                board.push(ours)

            if waiting > 8 and (bv.grid_of(board, bottom) != grid).sum() > 1:
                try:
                    new, _, _ = bv.read_position(eyes, bottom_color=bottom)
                    new.turn = ai_color
                    if new.is_valid() and new.board_fen() != board.board_fen():
                        say("log", f"I got lost; I read the whole board again.\nFEN: {new.fen()}")
                        board = new
                        if ponderer:
                            ponderer.stop()
                        last_change = time.time()
                        continue
                except bv.VisionError:
                    pass

            if waiting > 30:
                moved = find_board(say, stop, attempts=1)
                if moved and (abs(moved.x - eyes.x) > 3 or abs(moved.y - eyes.y) > 3):
                    say("log", "The board moved; following it.")
                    moved.occupied_threshold, moved.color_threshold = eyes.occupied_threshold, eyes.color_threshold
                    moved.templates = eyes.templates
                    eyes = moved
                last_change = time.time()
                say("status", "Waiting for the rival's move...")
            wait_or_stop(stop, 0.25)

        result = board.result(claim_draw=True)
        if board.is_checkmate():
            won = (not board.turn) == ai_color
            text = "THE AI WON!" if won else "The rival won."
            session["outcome"] = "win" if won else "loss"
        else:
            text = "Draw."
            session["outcome"] = "draw"
        say("status", f"{text}  ({result})")
        save_pgn(board, AI_NAME if ai_color == chess.WHITE else "Rival",
                 "Rival" if ai_color == chess.WHITE else AI_NAME, "Screen game")
        return _end(say, f"Game over: {result}. {text}")

    except Stopped:
        return _end(say, "Stopped.")
    except pyautogui.FailSafeException:
        session["outcome"] = "stopped"
        return _end(say, "Stopped: the mouse went into a screen corner.")
    finally:
        if ponderer:
            ponderer.close()
        if ai:
            ai.quit()


def near_start(board):
    """True if it is the starting position or one move away from it."""
    start = chess.Board()
    if board.board_fen() == start.board_fen():
        return True
    for m in start.legal_moves:
        start.push(m)
        same = start.board_fen() == board.board_fen()
        start.pop()
        if same:
            return True
    return False


# ------------------------------------------------------------------ games in a row

def buttons_in_game(opts, session):
    """Buttons with the wanted texts, ONLY inside the game window and near the board
    (so it never presses texts in other windows)."""
    board_center = session.get("center") if session else None
    if not board_center:
        return []
    window = screen_text.window_region_at(*board_center)
    if not window:
        return []
    board_side = session.get("size", 60) * 8
    cx, cy = board_center
    x1, y1 = max(window[0], cx - board_side * 1.5), max(window[1], cy - board_side * 1.2)
    x2 = min(window[0] + window[2], cx + board_side * 1.5)
    y2 = min(window[1] + window[3], cy + board_side * 1.2)
    if x2 <= x1 or y2 <= y1:
        return []
    return screen_text.find_buttons(opts.button_texts, (x1, y1, x2 - x1, y2 - y1))


def play_again_button(opts, session, only_new=True):
    """Returns (x, y, text, n) of the button to play again, or None.
    Prefers buttons that appeared after the game started: many games always show a
    'New game' button, and that one doesn't mean the game ended."""
    previous = session.get("previous_buttons", set()) if session else set()
    buttons = buttons_in_game(opts, session)
    new = [b for b in buttons if screen_text.signature(b) not in previous]
    if new:
        return new[0]
    if not only_new and buttons:
        return buttons[0]
    return None


def play_series(opts: Options, say=console_messages, stop: threading.Event | None = None):
    """Plays one game after another: when a game ends it finds 'Play again', presses it and continues."""
    stop = stop or threading.Event()
    if not screen_text.available():
        say("log", "I couldn't use the Windows text reader; playing a single game.")
        return play_game(opts, say, stop)
    session = {}
    count = {"played": 0, "won": 0, "drawn": 0, "lost": 0}
    failures_in_a_row = 0
    sp = SPEEDS.get(opts.speed, SPEEDS[DEFAULT_SPEED])
    while not stop.is_set():
        play_game(opts, say, stop, session)
        outcome = session.get("outcome")
        if stop.is_set() or outcome == "stopped":
            break
        if outcome in ("win", "loss", "draw", "ended"):
            count["played"] += 1
            count["won"] += outcome == "win"
            count["lost"] += outcome == "loss"
            count["drawn"] += outcome == "draw"
            failures_in_a_row = 0
        else:
            failures_in_a_row += 1
            if failures_in_a_row >= 3:
                say("end", "Stopping: three times in a row I couldn't start a game.")
                break
        say("info", {"games": f"{count['played']} played · {count['won']} won · "
                              f"{count['drawn']} drawn · {count['lost']} lost"})

        # look for the "Play again" button for up to 90 seconds
        say("status", "Looking for the play again button...")
        button, deadline = None, time.time() + 90
        while not stop.is_set() and time.time() < deadline:
            # first a new button; after 10 s, also one that was already there (e.g. "New game")
            button = play_again_button(opts, session, only_new=time.time() < deadline - 80)
            if button:
                break
            stop.wait(1.5)
        if stop.is_set():
            break
        if not button:
            say("end", "I couldn't find the play again button. If it says something else, "
                       "type it in 'Button text'.")
            break
        x, y, text = button[:3]
        say("log", f"Pressing \"{text.strip()}\" at ({x:.0f}, {y:.0f}).")
        say("status", f"Pressing \"{text.strip()}\" and starting another game")
        try:
            real_mouse.focus_window_at(x, y)
            real_mouse.click(x, y, max(0.15, sp["move"]), max(0.06, sp["hold"]))
        except pyautogui.FailSafeException:
            say("end", "Stopped: the mouse went into a screen corner.")
            break
        session["only_from_start"] = True
        stop.wait(3)
    say("end", f"Done. Games: {count['played']}, won {count['won']}, "
               f"drawn {count['drawn']}, lost {count['lost']}.")


def _end(say, text):
    say("end", text)
    return text


# ------------------------------------------------------------------ console

def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    p = argparse.ArgumentParser(description="Chess Screen AI: reads the screen and plays chess")
    p.add_argument("--time", type=float, default=1.0, help="Seconds the AI thinks per move")
    p.add_argument("--turn", choices=["ai", "rival"], help="Whose turn it is, if starting mid-game")
    p.add_argument("--color", choices=["white", "black"], help="AI color (normally detected automatically)")
    p.add_argument("--read-only", action="store_true", help="Only show the position it sees")
    p.add_argument("--delay", type=float, default=3.0, help="Seconds before starting")
    p.add_argument("--speed", choices=list(SPEEDS), default=DEFAULT_SPEED, help="Mouse speed")
    p.add_argument("--move-style", choices=list(MOVE_STYLES), default=DEFAULT_MOVE_STYLE)
    p.add_argument("--no-think-ahead", action="store_true", help="Don't think during the rival's turn")
    p.add_argument("--series", action="store_true", help="When a game ends, press 'Play again' and continue")
    a = p.parse_args()
    opts = Options(time=a.time, turn=a.turn, color=a.color, read_only=a.read_only, delay=a.delay,
                   speed=a.speed, move_style=a.move_style, think_ahead=not a.no_think_ahead, series=a.series)
    try:
        if opts.series and not opts.read_only:
            play_series(opts)
        else:
            play_game(opts)
    except KeyboardInterrupt:
        print("\nStopped with Ctrl+C.")


if __name__ == "__main__":
    main()
