# ♞ Chess Screen AI

**A chess AI that sees your screen and plays on its own.**

Chess Screen AI looks at your screen, finds a chess board by itself, recognizes every piece,
decides the best move and plays it with your mouse — against the chess bot you have open, in
any program or website with a 2D board. A small window shows at all times what it is doing.

![Chess Screen AI window](docs/screenshot.png)

> **Windows only.** Made to practice and experiment against computer bots.
> Please read [Fair play](#fair-play) before using it.

---

## Download

1. Go to [**Releases**](../../releases/latest) and download **`Chess-Screen-AI-windows.zip`**.
2. Extract the zip anywhere. Keep the folder together: the app needs the `engine` folder next to it.
3. Double-click **`Chess Screen AI.exe`**.

No installation and no Python needed. Windows SmartScreen may warn about an unknown publisher
the first time, because the app isn't code-signed: choose *More info → Run anyway*.

---

## Features

| | |
|---|---|
| 🔍 **Finds the board by itself** | Any size, any position on the screen, any board colors. No calibration. |
| ♟️ **Recognizes every piece** | Learns a piece set once from a starting position and remembers it, so it can join a game already in progress. |
| 🧠 **Plays very strong chess** | A full-strength chess engine picks every move. You choose how many seconds it thinks per move. |
| ⚡ **Thinks during the rival's turn** | Predicts the rival's 5 most likely replies and prepares an answer to each one, so it often replies instantly. |
| 🖱️ **Moves like a real mouse** | Uses real Windows mouse input (`SendInput`), so it also works in games that ignore simulated cursors, such as Roblox. Click-and-click or drag, with four speeds. |
| 🔁 **Games in a row** | When a game ends, it reads the screen (Windows' built-in OCR), presses *Play again* / *Rematch* and starts the next game. |
| 🪟 **Shows what it is doing** | Current action, evaluation, the rival scenarios it is thinking about, move list, win/loss counter. |
| 💾 **Saves your games** | Every game goes to `games.pgn`, which opens in any chess program. |

---

## How to use it

1. **Open a game against a computer bot** with a flat 2D board seen from above.
   The AI plays the color at the **bottom** of the board.
2. **First time with a new piece set:** start a *new* game, so the AI sees the starting
   position once and learns the pieces. After that it recognizes them in any position.
3. Open **Chess Screen AI** and press **Start** (or **F5**). You have 3 seconds to bring the
   game window to the front.
4. **Don't touch the mouse** while it plays.

**To stop it:** press **Stop** (or **Esc**), or move the mouse into **any corner of the screen**
(emergency stop).

Want to try it safely first? Open **`test_bot.html`** (included in the zip): a tiny local chess
bot made for testing, with a *Play again* button at the end of each game.

### Options

| Option | What it does |
|---|---|
| **Seconds per move** | How long the AI thinks for each move. More time = stronger. |
| **Turn** | *Automatic* works it out from the highlighted last move. Set it by hand if it starts mid-game and guesses wrong. |
| **Mouse speed** | *Fast*, *Normal*, *Slow*, *Very slow*. If a game misses moves, use a slower one. If a move still doesn't register, the AI repeats it at a slower speed automatically. |
| **Move** | *Click and click* (piece, then target square) or *Drag*. |
| **Think while the rival thinks** | Prepares replies during the rival's turn (on by default). |
| **Games in a row** | When a game ends, presses the play-again button and starts another one. |
| **Button text to play again** | Texts it looks for, comma separated. The first ones have priority. It tolerates small OCR mistakes. |
| **Read only** | Only reads and shows the position it sees — handy to check that it reads your board correctly. |
| **Window always on top** | Keeps the window visible. Place it where it doesn't cover the board. |

All choices are remembered in `settings.json`.

### Tips

- The board must be **fully visible**, flat and seen from above. 3D boards or boards with heavy
  textures aren't supported.
- If your game's play-again button says something else, add that text to *Button text to play again*.
  The app only looks for it **inside the game window and near the board**, so it never presses
  buttons in other windows.
- Promotions are always to a queen.

---

## How it works

```
 screen ──► Eyes ──────────► Brain ──────────► Hands ──► mouse
           board_vision.py   chess engine      real_mouse.py
           (find board,      + thinking ahead
            read pieces)     screen_player.py
```

1. **Finding the board** (`board_vision.py`) — takes a screenshot and looks for flat squares of the
   same size aligned on a grid, then tests where the 8×8 board starts by checking the alternating
   light/dark pattern.
2. **Reading the pieces** — for each square it extracts the piece's filled silhouette and compares
   it with silhouettes learned from a starting position. Piece color comes from the silhouette's
   brightness. Whose turn it is comes from the highlighted last-move squares.
3. **Following the game** — after the AI moves, it watches the board and matches what it sees
   against every legal move of the rival, so a misread pixel never invents a move.
4. **Thinking ahead** (`screen_player.py`, `Ponderer`) — while the rival thinks, the engine analyses
   the rival's most likely replies and caches the answer to each. If the rival plays one of them,
   the reply is instant.
5. **Moving the mouse** (`real_mouse.py`) — real `SendInput` events with smooth motion, so the
   target app sees genuine mouse movement.
6. **Playing again** (`screen_text.py`) — Windows' built-in OCR reads the area around the board and
   finds the play-again button.

---

## Run from source

Requirements: **Windows 10/11** and **Python 3.12+**.

```powershell
git clone https://github.com/vicenVRM/chess-screen-ai.git
cd chess-screen-ai
python -m pip install -r requirements.txt
```

Download the **Stockfish** engine for Windows from <https://stockfishchess.org/download/> and put
`stockfish*.exe` in an **`engine`** folder inside the project. Then:

```powershell
python app.py                      # the window
python screen_player.py --help     # the screen player from the console
python chess_ai.py --games 4       # the AI against a practice bot, no screen involved
```

### Build the .exe

```powershell
python -m pip install pyinstaller
.\build.ps1
```

It creates `dist\Chess Screen AI.exe` and the release zip `dist\Chess-Screen-AI-windows.zip`.

### Project structure

| File | Purpose |
|---|---|
| `app.py` | The window (tkinter). Entry point of the .exe. |
| `screen_player.py` | Plays a game on screen: reading, thinking ahead, moving, games in a row. |
| `board_vision.py` | Finds the board and recognizes the pieces. |
| `chess_ai.py` | Starts the engine, saves games, console mode. |
| `real_mouse.py` | Real mouse input with `SendInput`. |
| `screen_text.py` | Windows OCR to find the play-again button. |
| `test_bot.html` | Local chess bot for testing. |
| `build.ps1` | Builds the .exe and the release zip. |

---

## Fair play

Chess Screen AI is meant for **playing against computer bots** — to experiment with computer
vision and automation, test bots, or watch an engine play.

**Do not use it against real people.** Getting help from a chess engine while playing a person is
cheating, it is unfair to your opponent, and it breaks the rules of every chess website and game.
Some games also don't allow automation at all, even against bots; check their rules first.
You are responsible for how you use this software.

---

## Credits

- **[Stockfish](https://stockfishchess.org)** — the chess engine that powers the AI's moves
  (GNU GPL v3). The release zip includes an unmodified Stockfish binary with its license;
  its source code is at <https://github.com/official-stockfish/Stockfish>.
- **[python-chess](https://github.com/niklasf/python-chess)** — chess rules and engine communication (GNU GPL v3).
- **[OpenCV](https://opencv.org)**, **[NumPy](https://numpy.org)**, **[mss](https://github.com/BoboTiG/python-mss)**,
  **[PyAutoGUI](https://github.com/asweigart/pyautogui)**, **[Pillow](https://python-pillow.org)**,
  **[PyWinRT](https://github.com/pywinrt/pywinrt)** (Windows OCR) and
  **[chess.js](https://github.com/jhlywa/chess.js)** (test bot).

## License

Chess Screen AI is free software, released under the **GNU General Public License v3.0** —
see [LICENSE](LICENSE).
