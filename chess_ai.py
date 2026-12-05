"""
Chess Screen AI: the chess brain (no screen involved).

Console examples:
  python chess_ai.py                         # 1 game against a 2000 Elo bot
  python chess_ai.py --games 4 --rival-elo 2800
  python chess_ai.py --rival-engine C:\\path\\other_engine.exe
  python chess_ai.py --mode human            # you play against the AI
"""

import argparse
import datetime
import glob
import os
import sys

import chess
import chess.engine
import chess.pgn

from app_paths import APP_DIR

AI_NAME = "Chess Screen AI"

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


# ---------------------------------------------------------------- brain

def find_engine():
    """Finds the AI's engine: in an 'engine' folder next to the app, or in an
    'instalaciones' folder in one of the parent folders."""
    places = [os.path.join(APP_DIR, "engine"), os.path.join(APP_DIR, "motor")]
    folder = APP_DIR
    for _ in range(4):
        places.append(os.path.join(folder, "instalaciones"))
        folder = os.path.dirname(folder)
    for place in places:
        found = glob.glob(os.path.join(place, "**", "stockfish*.exe"), recursive=True)
        if found:
            return found[0]
    sys.exit("I can't find the AI's engine. Put it in an 'engine' folder next to the app.")


def open_ai(path):
    """The AI at full strength."""
    engine = chess.engine.SimpleEngine.popen_uci(path)
    threads = max(1, (os.cpu_count() or 2) - 2)
    engine.configure({"Threads": threads, "Hash": 512})
    return engine


def open_rival(engine_path, rival_path, elo):
    """A practice bot: another UCI engine, or the same engine limited to some Elo."""
    if rival_path:
        return chess.engine.SimpleEngine.popen_uci(rival_path), os.path.basename(rival_path)
    engine = chess.engine.SimpleEngine.popen_uci(engine_path)
    options = engine.options
    minimum = options["UCI_Elo"].min if "UCI_Elo" in options else 1320
    maximum = options["UCI_Elo"].max if "UCI_Elo" in options else 3190
    elo = max(minimum, min(maximum, elo))
    engine.configure({"UCI_LimitStrength": True, "UCI_Elo": elo, "Threads": 1})
    return engine, f"Bot {elo} Elo"


def save_pgn(board, white, black, event="Game"):
    """Appends the game to games.pgn (it opens in any chess program)."""
    game = chess.pgn.Game.from_board(board)
    game.headers.update({"Event": event, "White": white, "Black": black,
                         "Date": datetime.date.today().strftime("%Y.%m.%d")})
    try:
        with open(os.path.join(APP_DIR, "games.pgn"), "a", encoding="utf-8") as f:
            f.write(str(game) + "\n\n")
    except OSError:
        pass


# ---------------------------------------------------------------- console games

def ai_move(ai, board, seconds):
    result = ai.play(board, chess.engine.Limit(time=seconds), info=chess.engine.INFO_ALL)
    return result.move, result.info


def play_vs_bot(args, path):
    ai = open_ai(path)
    rival, rival_name = open_rival(path, args.rival_engine, args.rival_elo)
    ai_points = 0.0
    try:
        for n in range(1, args.games + 1):
            ai_white = (n % 2 == 1)
            board = chess.Board()
            print(f"\n===== Game {n}/{args.games}: AI plays "
                  f"{'white' if ai_white else 'black'} vs {rival_name} =====")
            while not board.is_game_over(claim_draw=True):
                ai_turn = (board.turn == chess.WHITE) == ai_white
                num = f"{board.fullmove_number}{'.' if board.turn == chess.WHITE else '...'}"
                if ai_turn:
                    move, _ = ai_move(ai, board, args.time)
                    text = f"{num} {board.san(move)}  [AI]"
                else:
                    move = rival.play(board, chess.engine.Limit(time=args.rival_time)).move
                    text = f"{num} {board.san(move)}  [rival]"
                print(text)
                board.push(move)

            result = board.result(claim_draw=True)
            if result == "1/2-1/2":
                ai_points += 0.5
                outcome = "Draw"
            elif (result == "1-0") == ai_white:
                ai_points += 1
                outcome = "THE AI WON!"
            else:
                outcome = "The rival bot won"
            print(f"\n{board}\n\nResult: {result}  ->  {outcome}")
            save_pgn(board, AI_NAME if ai_white else rival_name,
                     rival_name if ai_white else AI_NAME, "AI vs bot")
        print(f"\n===== Final score: AI {ai_points} - {args.games - ai_points} {rival_name} =====")
        print(f"Games saved to {os.path.join(APP_DIR, 'games.pgn')}")
    finally:
        ai.quit()
        rival.quit()


def play_vs_human(args, path):
    ai = open_ai(path)
    board = chess.Board()
    color = input("Do you want white or black? (w/b): ").strip().lower()
    human_white = not color.startswith("b")
    print("Type moves like e4, Nf3, O-O or e2e4. 'quit' to stop.\n")
    try:
        while not board.is_game_over(claim_draw=True):
            print(f"\n{board}\n")
            if (board.turn == chess.WHITE) == human_white:
                text = input("Your move: ").strip()
                if text.lower() == "quit":
                    break
                try:
                    move = board.parse_san(text)
                except ValueError:
                    try:
                        move = chess.Move.from_uci(text)
                        if move not in board.legal_moves:
                            raise ValueError
                    except ValueError:
                        print("Illegal or mistyped move, try again.")
                        continue
                board.push(move)
            else:
                move, _ = ai_move(ai, board, args.time)
                print(f"AI plays: {board.san(move)}")
                board.push(move)
        print(f"\n{board}\nResult: {board.result(claim_draw=True)}")
        save_pgn(board, "You" if human_white else AI_NAME, AI_NAME if human_white else "You", "You vs AI")
    finally:
        ai.quit()


def main():
    p = argparse.ArgumentParser(description="Chess Screen AI in the console")
    p.add_argument("--mode", choices=["bot", "human"], default="bot")
    p.add_argument("--games", type=int, default=1)
    p.add_argument("--rival-elo", type=int, default=2000, help="Elo of the rival bot (1320 to 3190)")
    p.add_argument("--rival-engine", help="Path to another UCI engine to use as the rival")
    p.add_argument("--time", type=float, default=1.0, help="Seconds per move for the AI")
    p.add_argument("--rival-time", type=float, default=0.5, help="Seconds per move for the rival")
    args = p.parse_args()

    path = find_engine()
    if args.mode == "bot":
        play_vs_bot(args, path)
    else:
        play_vs_human(args, path)


if __name__ == "__main__":
    main()
