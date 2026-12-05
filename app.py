"""
Chess Screen AI window: shows at all times what the bot is doing.
This is what becomes "Chess Screen AI.exe".
"""

import json
import os
import queue
import sys
import threading
import tkinter as tk
import traceback
from tkinter import ttk

import screen_player as player
from app_paths import APP_DIR

BACKGROUND = "#1b1d23"
CARD = "#262932"
TEXT = "#e8e8ec"
DIM = "#9a9cab"
STATUS_COLORS = {
    "wait": "#6cb6ff",
    "think": "#f2c14e",
    "move": "#57d37f",
    "win": "#57d37f",
    "bad": "#ff6b6b",
    "normal": TEXT,
}

SETTINGS = os.path.join(APP_DIR, "settings.json")


def read_settings():
    try:
        with open(SETTINGS, encoding="utf-8-sig") as f:   # accepts files with or without a BOM
            return json.load(f)
    except Exception:
        return {}


def save_settings(changes):
    data = read_settings()
    data.update(changes)
    try:
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass


def color_for(text):
    t = text.lower()
    if "ai won" in t:
        return STATUS_COLORS["win"]
    if "rival won" in t or "couldn't" in t or "don't know" in t or "not valid" in t:
        return STATUS_COLORS["bad"]
    if "thinking about the best" in t:
        return STATUS_COLORS["think"]
    if "moving" in t:
        return STATUS_COLORS["move"]
    if "waiting" in t or "looking" in t or "starting" in t:
        return STATUS_COLORS["wait"]
    return STATUS_COLORS["normal"]


class Window:
    def __init__(self, root):
        self.root = root
        self.queue = queue.Queue()
        self.stop_event = threading.Event()
        self.thread = None
        saved = read_settings()

        root.title("Chess Screen AI")
        root.configure(bg=BACKGROUND)
        try:   # knight icon (inside the .exe it lives in PyInstaller's temporary folder)
            base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
            root.iconbitmap(os.path.join(base, "icon.ico"))
        except Exception:
            pass
        root.geometry("+40+60")
        root.attributes("-topmost", True)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox", fieldbackground=CARD, background=CARD, foreground=TEXT,
                        arrowcolor=TEXT, bordercolor=CARD)
        style.map("TCombobox", fieldbackground=[("readonly", CARD)], foreground=[("readonly", TEXT)],
                  selectbackground=[("readonly", CARD)], selectforeground=[("readonly", TEXT)])
        root.option_add("*TCombobox*Listbox.background", CARD)
        root.option_add("*TCombobox*Listbox.foreground", TEXT)

        # --- title
        tk.Label(root, text="♞  Chess Screen AI", bg=BACKGROUND, fg=TEXT,
                 font=("Segoe UI", 18, "bold")).pack(anchor="w", padx=16, pady=(14, 0))
        tk.Label(root, text="A chess AI that sees your screen and plays on its own",
                 bg=BACKGROUND, fg=DIM, font=("Segoe UI", 9)).pack(anchor="w", padx=16)

        # --- big status
        card = tk.Frame(root, bg=CARD)
        card.pack(fill="x", padx=16, pady=(12, 8))
        tk.Label(card, text="WHAT IT IS DOING", bg=CARD, fg=DIM,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=12, pady=(10, 0))
        self.status = tk.Label(card, text="Ready to start", bg=CARD, fg=TEXT,
                               font=("Segoe UI", 15, "bold"), wraplength=420, justify="left")
        self.status.pack(anchor="w", padx=12, pady=(2, 12))

        # --- data
        data = tk.Frame(root, bg=BACKGROUND)
        data.pack(fill="x", padx=16)
        self.values = {}
        for i, (key, name) in enumerate([("color", "AI color"), ("move_number", "Move"),
                                         ("evaluation", "Evaluation"), ("board", "Board"),
                                         ("foreseen", "Moves it had already foreseen"),
                                         ("games", "Games in a row")]):
            box = tk.Frame(data, bg=CARD)
            box.grid(row=i // 2, column=i % 2, sticky="nsew", padx=(0 if i % 2 == 0 else 4, 0 if i % 2 else 4), pady=4)
            tk.Label(box, text=name, bg=CARD, fg=DIM, font=("Segoe UI", 8)).pack(anchor="w", padx=10, pady=(6, 0))
            v = tk.Label(box, text="—", bg=CARD, fg=TEXT, font=("Segoe UI", 11, "bold"),
                         wraplength=190, justify="left")
            v.pack(anchor="w", padx=10, pady=(0, 6))
            self.values[key] = v
        data.columnconfigure(0, weight=1)
        data.columnconfigure(1, weight=1)

        # --- scenarios, moves and log
        self.scenarios = self._text_box("Rival scenarios it is thinking about", 3)
        self.moves = self._text_box("Moves", 4)
        self.log = self._text_box("Log", 3, small=True)

        # --- options
        options = tk.Frame(root, bg=BACKGROUND)
        options.pack(fill="x", padx=16, pady=(6, 0))
        tk.Label(options, text="Seconds per move", bg=BACKGROUND, fg=DIM,
                 font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w")
        self.seconds = tk.Spinbox(options, from_=0.2, to=10, increment=0.5, width=5,
                                  bg=CARD, fg=TEXT, buttonbackground=CARD, relief="flat",
                                  insertbackground=TEXT)
        self.seconds.delete(0, "end")
        self.seconds.insert(0, "1.0")
        self.seconds.grid(row=0, column=1, sticky="w", padx=(6, 16))
        tk.Label(options, text="Turn", bg=BACKGROUND, fg=DIM, font=("Segoe UI", 9)).grid(row=0, column=2, sticky="w")
        self.turn = ttk.Combobox(options, state="readonly", width=16,
                                 values=["Automatic", "AI to move", "Rival to move"])
        self.turn.current(0)
        self.turn.grid(row=0, column=3, sticky="w", padx=6)

        # mouse speed when moving the pieces
        tk.Label(options, text="Mouse speed", bg=BACKGROUND, fg=DIM,
                 font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", pady=(6, 0))
        speeds = list(player.SPEEDS)
        self.speed = ttk.Combobox(options, state="readonly", width=10, values=speeds)
        chosen = saved.get("speed", player.DEFAULT_SPEED)
        self.speed.current(speeds.index(chosen) if chosen in speeds else speeds.index(player.DEFAULT_SPEED))
        self.speed.grid(row=1, column=1, sticky="w", padx=(6, 0), pady=(6, 0))
        self.speed.bind("<<ComboboxSelected>>", lambda e: save_settings({"speed": self.speed.get()}))
        # how to move: click the piece then the target, or drag it
        tk.Label(options, text="Move", bg=BACKGROUND, fg=DIM,
                 font=("Segoe UI", 9)).grid(row=1, column=2, sticky="w", pady=(6, 0))
        styles = list(player.MOVE_STYLES)
        self.move_style = ttk.Combobox(options, state="readonly", width=16, values=styles)
        chosen = saved.get("move_style", player.DEFAULT_MOVE_STYLE)
        self.move_style.current(styles.index(chosen) if chosen in styles else 0)
        self.move_style.grid(row=1, column=3, sticky="w", padx=6, pady=(6, 0))
        self.move_style.bind("<<ComboboxSelected>>", lambda e: save_settings({"move_style": self.move_style.get()}))
        tk.Label(options, text="If the game doesn't register the moves: try a slower speed or \"Drag\".",
                 bg=BACKGROUND, fg=DIM, font=("Segoe UI", 8)).grid(row=2, column=0, columnspan=4, sticky="w")

        self.always_on_top = tk.BooleanVar(value=True)
        self.think_ahead = tk.BooleanVar(value=bool(saved.get("think_ahead", True)))
        self.series = tk.BooleanVar(value=bool(saved.get("series", False)))
        checks = [("Window always on top", self.always_on_top, self._on_top),
                  ("Think while the rival thinks", self.think_ahead,
                   lambda: save_settings({"think_ahead": self.think_ahead.get()})),
                  ("Games in a row (on its own)", self.series,
                   lambda: save_settings({"series": self.series.get()}))]
        for i, (text, var, cmd) in enumerate(checks):
            tk.Checkbutton(options, text=text, variable=var, command=cmd, bg=BACKGROUND, fg=TEXT,
                           selectcolor=CARD, activebackground=BACKGROUND, activeforeground=TEXT,
                           font=("Segoe UI", 9)).grid(row=3 + i // 2, column=(i % 2) * 2, columnspan=2,
                                                      sticky="w", pady=2)

        # texts of the button that starts another game (the text reader looks for any of them)
        tk.Label(options, text="Button text to play again (comma separated)", bg=BACKGROUND,
                 fg=DIM, font=("Segoe UI", 8)).grid(row=5, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.button_texts = tk.Entry(options, bg=CARD, fg=TEXT, insertbackground=TEXT, relief="flat",
                                     font=("Segoe UI", 9))
        self.button_texts.insert(0, saved.get("button_texts", player.screen_text.DEFAULT_BUTTON_TEXTS))
        self.button_texts.grid(row=6, column=0, columnspan=4, sticky="we", pady=(2, 0), ipady=3)
        self.button_texts.bind("<FocusOut>", lambda e: save_settings({"button_texts": self.button_texts.get()}))

        # --- buttons
        buttons = tk.Frame(root, bg=BACKGROUND)
        buttons.pack(fill="x", padx=16, pady=(6, 4))
        self.b_start = tk.Button(buttons, text="▶  Start", command=self.start, bg="#2f9e5b", fg="white",
                                 activebackground="#37b468", relief="flat", font=("Segoe UI", 11, "bold"),
                                 padx=14, pady=6, cursor="hand2")
        self.b_start.pack(side="left")
        self.b_stop = tk.Button(buttons, text="■  Stop", command=self.stop, bg="#a33a3a", fg="white",
                                activebackground="#c04646", relief="flat", font=("Segoe UI", 11, "bold"),
                                padx=14, pady=6, state="disabled", cursor="hand2")
        self.b_stop.pack(side="left", padx=8)
        self.b_read = tk.Button(buttons, text="Read only", command=lambda: self.start(read_only=True),
                                bg=CARD, fg=TEXT, activebackground="#333743", relief="flat",
                                font=("Segoe UI", 10), padx=10, pady=6, cursor="hand2")
        self.b_read.pack(side="right")

        tk.Label(root, text="F5 = Start · Esc = Stop · Emergency stop: move the mouse into a screen corner.",
                 bg=BACKGROUND, fg=DIM, font=("Segoe UI", 8)).pack(anchor="w", padx=16, pady=(2, 10))

        root.bind("<F5>", lambda e: self.start())
        root.bind("<Escape>", lambda e: self.stop())
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(100, self._check_queue)

    def _text_box(self, title, height, small=False):
        tk.Label(self.root, text=title.upper(), bg=BACKGROUND, fg=DIM,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=16, pady=(8, 2))
        t = tk.Text(self.root, height=height, bg=CARD, fg=TEXT if not small else DIM, relief="flat",
                    font=("Consolas", 9 if small else 10), wrap="word", padx=8, pady=6,
                    insertbackground=TEXT, state="disabled")
        t.pack(fill="both", expand=not small, padx=16)
        return t

    def _append(self, box, text):
        box.configure(state="normal")
        box.insert("end", text + "\n")
        box.see("end")
        box.configure(state="disabled")

    def _clear(self, box):
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.configure(state="disabled")

    def _on_top(self):
        self.root.attributes("-topmost", self.always_on_top.get())

    # --- player
    def start(self, read_only=False):
        if self.thread and self.thread.is_alive():
            return
        try:
            seconds = max(0.1, float(self.seconds.get().replace(",", ".")))
        except ValueError:
            seconds = 1.0
        turn = {1: "ai", 2: "rival"}.get(self.turn.current())
        texts = self.button_texts.get().strip() or player.screen_text.DEFAULT_BUTTON_TEXTS
        opts = player.Options(time=seconds, turn=turn, read_only=read_only, speed=self.speed.get(),
                              think_ahead=self.think_ahead.get(), move_style=self.move_style.get(),
                              series=self.series.get(), button_texts=texts)
        save_settings({"button_texts": self.button_texts.get()})
        for box in (self.scenarios, self.moves, self.log):
            self._clear(box)
        for v in self.values.values():
            v.configure(text="—")
        self.stop_event.clear()
        self.b_start.configure(state="disabled")
        self.b_read.configure(state="disabled")
        self.b_stop.configure(state="normal")
        self.thread = threading.Thread(target=self._run, args=(opts,), daemon=True)
        self.thread.start()

    def _run(self, opts):
        say = lambda kind, data: self.queue.put((kind, data))
        try:
            if opts.series and not opts.read_only:
                player.play_series(opts, say=say, stop=self.stop_event)
            else:
                player.play_game(opts, say=say, stop=self.stop_event)
        except BaseException as e:   # includes sys.exit inside the player
            say("log", traceback.format_exc(limit=3))
            say("end", f"Error: {e}")
        finally:
            say("finished", None)

    def stop(self):
        self.stop_event.set()
        self.status.configure(text="Stopping...", fg=DIM)

    def _check_queue(self):
        try:
            while True:
                kind, data = self.queue.get_nowait()
                if kind == "status":
                    self.status.configure(text=data, fg=color_for(data))
                elif kind == "info":
                    for k, v in data.items():
                        if k in self.values:
                            self.values[k].configure(text=str(v))
                elif kind == "scenarios":
                    self._clear(self.scenarios)
                    for line in data:
                        self._append(self.scenarios, line)
                elif kind == "move":
                    self._append(self.moves, data)
                    if data.endswith("(rival)"):
                        self._clear(self.scenarios)
                elif kind == "log":
                    self._append(self.log, data)
                elif kind == "end":
                    self._append(self.log, data)
                    if "won" not in self.status.cget("text").lower() or "stopped" in data.lower():
                        self.status.configure(text=data, fg=color_for(data))
                elif kind == "finished":
                    self.b_start.configure(state="normal")
                    self.b_read.configure(state="normal")
                    self.b_stop.configure(state="disabled")
        except queue.Empty:
            pass
        self.root.after(100, self._check_queue)

    def close(self):
        self.stop_event.set()
        self.root.after(300, self.root.destroy)


def main():
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", root.winfo_fpixels("1i") / 72)
    except Exception:
        pass
    Window(root)
    root.mainloop()


if __name__ == "__main__":
    main()
