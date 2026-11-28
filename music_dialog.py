"""Music picker and eight-second mix preview for the desktop app."""

import queue
import threading
import tkinter as tk
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from tkinter import filedialog, ttk

from native import PreviewPlayer
from soundtrack import PRESETS, Music, write_soundtrack

NO_MUSIC = "无背景音乐"
CUSTOM = "自定义音频"
AUDIO_TYPES = [
    ("音频文件", "*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.wma *.aif *.aiff"),
    ("所有文件", "*.*"),
]


class MusicDialog:
    def __init__(self, parent, music, apply):
        self.window = win = tk.Toplevel(parent)
        win.title("配乐设置")
        win.transient(parent)
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.apply = apply
        self.events = queue.Queue()
        self.preview_stop = None
        self.player = PreviewPlayer()
        self.playing = False
        self.timer = None
        self.custom = None
        selection = NO_MUSIC
        if music.source in PRESETS:
            selection = PRESETS[music.source]
        elif music.source != "none":
            self.custom = Path(music.source)
            selection = CUSTOM
        self.choice = tk.StringVar(win, selection)
        self.volume = tk.IntVar(win, music.volume)
        self.start = tk.StringVar(win, f"{music.start:g}")
        self.end = tk.StringVar(win, "" if music.end is None else f"{music.end:g}")
        self.foley = tk.BooleanVar(win, music.foley)
        self.note = tk.StringVar(win)
        panel = ttk.Frame(win, padding=(20, 16))
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(1, weight=1)

        def heading(text, row):
            ttk.Label(panel, text=text).grid(
                row=row, column=0, sticky="w", padx=(0, 12), pady=5
            )

        heading("背景音乐", 0)
        choices = ttk.Combobox(
            panel,
            textvariable=self.choice,
            values=[NO_MUSIC, *PRESETS.values(), CUSTOM],
            state="readonly",
            width=23,
        )
        choices.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        choices.bind("<<ComboboxSelected>>", self.select)
        ttk.Button(panel, text="导入音频…", command=self.browse).grid(
            row=0, column=2, sticky="e"
        )
        self.filename = ttk.Label(panel, wraplength=390)
        self.filename.grid(row=1, column=1, columnspan=2, sticky="w")
        heading("音乐音量", 2)
        self.slider = tk.Scale(
            panel,
            from_=0,
            to=100,
            orient="horizontal",
            variable=self.volume,
            resolution=1,
            showvalue=False,
            highlightthickness=0,
        )
        self.slider.grid(row=2, column=1, sticky="ew", padx=(0, 8))
        self.percent = ttk.Label(panel, width=8)
        self.percent.grid(row=2, column=2, sticky="w")
        heading("截取片段", 3)
        times = ttk.Frame(panel)
        times.grid(row=3, column=1, columnspan=2, sticky="w")
        ttk.Label(times, text="起点").pack(side="left")
        self.start_box = ttk.Entry(times, textvariable=self.start, width=7)
        self.start_box.pack(side="left", padx=(4, 8))
        ttk.Label(times, text="终点").pack(side="left")
        self.end_box = ttk.Entry(times, textvariable=self.end, width=7)
        self.end_box.pack(side="left", padx=(4, 5))
        ttk.Label(times, text="秒").pack(side="left")
        ttk.Label(panel, text="终点留空播到曲末。片段过短时自动循环。").grid(
            row=4, column=1, columnspan=2, sticky="w", pady=(2, 5)
        )
        ttk.Checkbutton(panel, text="保留快门、走纸和翻面声", variable=self.foley).grid(
            row=5, column=1, columnspan=2, sticky="w", pady=4
        )
        ttk.Label(
            panel, textvariable=self.note, wraplength=410, foreground="#6a483a"
        ).grid(row=6, column=0, columnspan=3, sticky="w", pady=(4, 0))
        actions = ttk.Frame(panel)
        actions.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.listen = ttk.Button(actions, text="试听 8 秒", command=self.toggle_preview)
        self.listen.pack(side="left")
        ttk.Button(actions, text="应用", command=self.commit).pack(side="right")
        ttk.Button(actions, text="取消", command=self.close).pack(side="right", padx=6)
        for var in [self.start, self.end, self.foley, self.volume]:
            var.trace_add("write", self.changed)
        self.refresh()
        win.bind("<Escape>", lambda _event: self.close())
        win.wait_visibility()
        win.grab_set()
        win.focus_set()

    def changed(self, *_):
        self.stop()
        self.note.set("")
        self.percent.configure(text=f"{self.volume.get()}%")

    def refresh(self):
        active = self.choice.get() != NO_MUSIC
        for widget in [self.slider, self.start_box, self.end_box]:
            widget.configure(state="normal" if active else "disabled")
        self.filename.configure(
            text=str(self.custom) if self.choice.get() == CUSTOM and self.custom else ""
        )
        self.percent.configure(text=f"{self.volume.get()}%")

    def select(self, _event=None):
        self.stop()
        self.start.set("0")
        self.end.set("")
        if self.choice.get() == CUSTOM and self.custom is None:
            self.browse()
        self.refresh()

    def browse(self):
        self.stop()
        chosen = filedialog.askopenfilename(
            parent=self.window, title="选择背景音乐", filetypes=AUDIO_TYPES
        )
        if chosen:
            self.custom = Path(chosen).resolve()
            self.choice.set(CUSTOM)
            self.start.set("0")
            self.end.set("")
        elif self.choice.get() == CUSTOM and self.custom is None:
            self.choice.set(NO_MUSIC)
        self.refresh()

    def selection(self):
        choice = self.choice.get()
        if choice == NO_MUSIC:
            return Music(volume=self.volume.get(), foley=self.foley.get())
        if choice == CUSTOM:
            if not self.custom or not self.custom.is_file():
                raise ValueError("请先导入可读取的音频文件。")
            source = str(self.custom)
        else:
            source = next(key for key, label in PRESETS.items() if label == choice)
        try:
            start = float(self.start.get().strip() or "0")
            end = float(self.end.get()) if self.end.get().strip() else None
        except ValueError as exc:
            raise ValueError("起点和终点请填写秒数，例如 12.5。") from exc
        settings = Music(source, self.volume.get(), start, end, self.foley.get())
        settings.validate()
        return settings

    def commit(self):
        try:
            self.apply(self.selection())
        except (ValueError, OSError) as exc:
            self.note.set(str(exc))
            return
        self.close()

    def stop(self):
        if self.preview_stop is None:
            return
        if self.playing:
            with suppress(RuntimeError, OSError):
                self.player.stop()
            self.playing = False
        self.preview_stop.set()
        self.preview_stop = None
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        self.listen.configure(text="试听 8 秒")

    def toggle_preview(self):
        if self.preview_stop is not None:
            self.stop()
            self.note.set("")
            return
        try:
            settings = self.selection()
        except ValueError as exc:
            self.note.set(str(exc))
            return
        token = threading.Event()
        self.preview_stop = token
        self.listen.configure(text="停止试听")
        self.note.set("正在准备试听…")
        threading.Thread(
            target=self.prepare_preview, args=(token, settings), daemon=True
        ).start()
        self.timer = self.window.after(60, self.poll)

    def prepare_preview(self, token, settings):
        try:
            with TemporaryDirectory(prefix="polaroid-preview-") as tmp:
                path = Path(tmp) / "preview.wav"
                write_soundtrack(path, 1, 8, settings, token.is_set)
                self.events.put((token, path, None))
                token.wait()
        except InterruptedError:
            return
        except Exception as exc:  # noqa: BLE001 -- present decoder and device errors to the listener.
            self.events.put((token, None, str(exc)))

    def poll(self):
        self.timer = None
        while not self.events.empty():
            token, path, error = self.events.get_nowait()
            if token is not self.preview_stop:
                continue
            if error:
                self.stop()
                self.note.set(error)
                return
            try:
                self.player.play(path)
            except (RuntimeError, OSError) as exc:
                self.stop()
                self.note.set(f"播放失败：{exc}")
                return
            self.playing = True
            self.note.set("")
            self.timer = self.window.after(8050, self.stop)
            return
        if self.preview_stop is not None:
            self.timer = self.window.after(60, self.poll)

    def close(self):
        self.stop()
        self.window.destroy()
