"""Desktop photo picker and command-line entry point."""

import argparse
import queue
import sys
import threading
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, ttk

from native import IS_MAC, show_video
from soundtrack import Music, load_music, save_music

ASSETS = Path(__file__).resolve().parent / "assets"
BG = "#f6f4ee"
INK = "#23352f"
MUTED = "#53655a"
FONT = "PingFang SC" if IS_MAC else "Microsoft YaHei UI"


class Maker:
    def __init__(self, root, images, output, merge=True, motion="lively", music=None):
        self.root = root
        self.output = output
        self.music = load_music() if music is None else music
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.running = self.closing = False
        self.last = None
        self.photos = list(map(Path, images))
        self.merge = tk.BooleanVar(value=merge)
        self.motion = tk.StringVar(value=motion)
        root.title("拍立得生成器")
        self.finder_files = []
        self.finder_timer = None
        if IS_MAC:
            root.createcommand("::tk::mac::OpenDocument", self.receive_documents)
        else:
            root.iconbitmap(str(ASSETS / "app.ico"))
        root.configure(bg=BG)
        root.minsize(560, 590)
        root.geometry("640x660")
        root.protocol("WM_DELETE_WINDOW", self.close)
        panel = tk.Frame(root, bg=BG, padx=28, pady=20)
        panel.pack(fill="both", expand=True)
        tk.Label(panel, text="拍立得短片", font=(FONT, 22, "bold"), fg=INK, bg=BG).pack(
            anchor="w"
        )
        tk.Label(
            panel,
            text="1080 × 1920  ·  30 fps  ·  MP4",
            font=(FONT, 10),
            fg=MUTED,
            bg=BG,
        ).pack(anchor="w", pady=(1, 14))
        toolbar = tk.Frame(panel, bg=BG)
        toolbar.pack(fill="x")
        self.add = ttk.Button(toolbar, text="添加图片…", command=self.choose)
        self.add.pack(side="left")
        self.reorder = []
        for label, action in [
            ("移除", self.remove),
            ("下移", lambda: self.move(1)),
            ("上移", lambda: self.move(-1)),
        ]:
            button = ttk.Button(toolbar, text=label, command=action, width=5)
            button.pack(side="right", padx=(4, 0))
            self.reorder.append(button)
        items = tk.Frame(panel)
        items.pack(fill="x", pady=(6, 9))
        self.listbox = tk.Listbox(
            items,
            height=5,
            exportselection=False,
            font=(FONT, 10),
            activestyle="none",
            selectbackground="#376453",
            selectforeground="white",
            highlightthickness=0,
        )
        scrollbar = ttk.Scrollbar(items, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.listbox.pack(side="left", fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", lambda _event: self.update_controls())
        self.options = []
        for title, variable, choices in [
            ("多图输出", self.merge, [("合成一条", True), ("每张一条", False)]),
            ("展示动效", self.motion, [("灵动", "lively"), ("轻柔", "gentle")]),
        ]:
            line = tk.Frame(panel, bg=BG)
            line.pack(fill="x", pady=(0, 4))
            tk.Label(
                line, text=title, fg=MUTED, bg=BG, font=(FONT, 10), width=9, anchor="w"
            ).pack(side="left")
            for label, value in choices:
                option = tk.Radiobutton(
                    line,
                    text=label,
                    variable=variable,
                    value=value,
                    fg=INK,
                    bg=BG,
                    activebackground=BG,
                    font=(FONT, 10),
                    command=self.update_controls,
                )
                option.pack(side="left", padx=(0, 10))
                self.options.append(option)
        audio_line = tk.Frame(panel, bg=BG)
        audio_line.pack(fill="x", pady=(2, 5))
        tk.Label(
            audio_line,
            text="背景音乐",
            fg=MUTED,
            bg=BG,
            font=(FONT, 10),
            width=9,
            anchor="w",
        ).pack(side="left")
        self.music_label = tk.Label(
            audio_line,
            text=self.music.title(),
            anchor="w",
            fg=INK,
            bg=BG,
            font=(FONT, 10),
        )
        self.music_label.pack(side="left", fill="x", expand=True)
        self.music_button = ttk.Button(
            audio_line, text="配乐设置与试听…", command=self.configure_music
        )
        self.music_button.pack(side="right")
        self.options.append(self.music_button)
        self.pick = tk.Button(
            panel,
            text="生成短片",
            command=lambda: self.start(self.photos),
            bg="#285847",
            activebackground="#204838",
            fg="white",
            activeforeground="white",
            relief="flat",
            cursor="hand2",
            font=(FONT, 12, "bold"),
            pady=5,
        )
        self.pick.pack(fill="x", pady=(6, 0))
        row = tk.Frame(panel, bg=BG)
        row.pack(fill="x", pady=(10, 8))
        self.destination = tk.Label(
            row, text="", anchor="w", fg=MUTED, bg=BG, font=(FONT, 9), wraplength=422
        )
        self.destination.pack(side="left", fill="x", expand=True)
        self.change = ttk.Button(row, text="更改位置", command=self.choose_output)
        self.change.pack(side="right")
        self.show_destination()
        self.status = tk.StringVar(
            value=f"选图时可用 {'⌘' if IS_MAC else 'Ctrl'} 多选，也可以分次添加。"
        )
        tk.Label(
            panel, textvariable=self.status, anchor="w", fg=INK, bg=BG, font=(FONT, 10)
        ).pack(fill="x", pady=(4, 5))
        self.bar = ttk.Progressbar(panel, maximum=100)
        self.bar.pack(fill="x")
        self.log = tk.Text(
            panel,
            height=3,
            state="disabled",
            wrap="word",
            bg=BG,
            fg=INK,
            relief="flat",
            highlightthickness=0,
            font=(FONT, 9),
        )
        self.log.pack(fill="both", expand=True, pady=(8, 5))
        self.open_result = ttk.Button(
            panel, text="打开最新视频", command=self.play, state="disabled"
        )
        self.open_result.pack(anchor="e")
        self.refresh_list()
        if images:
            root.after(80, lambda: self.start(images))

    def configure_music(self):
        from music_dialog import MusicDialog

        MusicDialog(self.root, self.music, self.apply_music)

    def apply_music(self, music):
        save_music(music)
        self.music = music
        self.music_label.configure(text=music.title())

    def receive_documents(self, *paths):
        # Finder can deliver a single drop as several open-document events.
        self.finder_files.extend(Path(path) for path in paths)
        if self.finder_timer is not None:
            self.root.after_cancel(self.finder_timer)
        self.finder_timer = self.root.after(180, self.start_documents)

    def start_documents(self):
        self.finder_timer = None
        if self.running or self.closing or not self.finder_files:
            return
        self.photos, self.finder_files = self.finder_files, []
        self.refresh_list()
        self.start(self.photos)

    def show_destination(self):
        self.destination.configure(
            text="保存到　" + str(self.output or "原图所在文件夹")
        )

    def choose_output(self):
        directory = filedialog.askdirectory(
            parent=self.root, title="选择视频保存文件夹"
        )
        if directory:
            self.output = Path(directory)
            self.show_destination()

    def choose(self):
        filenames = filedialog.askopenfilenames(
            parent=self.root,
            title="选择一张或多张图片",
            filetypes=[("图片", "*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff")],
        )
        if filenames:
            index = len(self.photos)
            self.photos.extend(map(Path, filenames))
            self.refresh_list(index)

    def refresh_list(self, selected=0):
        self.listbox.delete(0, "end")
        for index, path in enumerate(self.photos, 1):
            self.listbox.insert("end", f" {index:02d}　{path.name}")
        if self.photos:
            selected = min(selected, len(self.photos) - 1)
            self.listbox.selection_set(selected)
            self.listbox.see(selected)
        self.update_controls()

    def update_controls(self):
        selected = self.listbox.curselection()
        index = selected[0] if selected else -1
        for button, available in zip(
            self.reorder,
            [index >= 0, 0 <= index < len(self.photos) - 1, index > 0],
            strict=True,
        ):
            button.configure(
                state="normal" if available and not self.running else "disabled"
            )
        n = len(self.photos)
        count = 1 if self.merge.get() else n
        if n:
            text = (
                f"生成 1 条合辑 · {n} 张图片"
                if n > 1 and self.merge.get()
                else f"生成 {count} 条短片"
            )
        else:
            text = "生成短片"
        self.pick.configure(
            text=text, state="normal" if n and not self.running else "disabled"
        )

    def move(self, direction):
        selected = self.listbox.curselection()
        if not selected:
            return
        index = selected[0]
        other = index + direction
        if 0 <= other < len(self.photos):
            self.photos[index], self.photos[other] = (
                self.photos[other],
                self.photos[index],
            )
            self.refresh_list(other)

    def remove(self):
        selected = self.listbox.curselection()
        if selected:
            self.photos.pop(selected[0])
            self.refresh_list(selected[0])

    def append(self, line):
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def play(self):
        if self.last and self.last.is_file():
            show_video(self.last)

    def start(self, images):
        if self.running or not images:
            return
        self.running = True
        for control in [self.add, *self.reorder, *self.options]:
            control.configure(state="disabled")
        self.pick.configure(state="disabled")
        self.change.configure(state="disabled")
        self.status.set("正在准备生成")
        self.bar["value"] = 0
        threading.Thread(
            target=self.run_batch,
            args=(
                tuple(map(Path, images)),
                self.output,
                self.merge.get(),
                self.motion.get(),
                self.music,
            ),
            daemon=False,
        ).start()
        self.root.after(60, self.poll)

    def run_batch(self, images, directory, merge, motion, music):
        jobs = [images] if merge else [(path,) for path in images]
        success = 0
        try:
            from exporter import render_sequence

            for i, group in enumerate(jobs):
                if self.stop.is_set():
                    break

                def progress(value, description, index=i):
                    self.events.put(
                        (
                            "progress",
                            (100 * index + value) / len(jobs),
                            f"{index + 1}/{len(jobs)}  {description}",
                        )
                    )

                try:
                    result = render_sequence(
                        group, directory, progress, self.stop.is_set, motion, music
                    )
                    self.events.put(("file", result))
                    success += 1
                except InterruptedError:
                    break
                except Exception as exc:  # noqa: BLE001 -- keep the remaining batch jobs available.
                    self.events.put(("error", f"{group[0].name}：{exc}"))
        except Exception as exc:  # noqa: BLE001 -- report startup errors in the window.
            self.events.put(("error", str(exc)))
        finally:
            self.events.put(("done", success, len(jobs)))

    def poll(self):
        while not self.events.empty():
            event = self.events.get_nowait()
            kind = event[0]
            if kind == "progress":
                self.bar["value"] = event[1]
                self.status.set(event[2])
            elif kind == "error":
                self.append(event[1])
            elif kind == "file":
                self.last = event[1]
                self.open_result.configure(state="normal")
                self.append(f"已保存　{self.last}")
            elif kind == "done":
                self.running = False
                if self.closing:
                    self.root.destroy()
                    return
                self.status.set(f"完成　已生成 {event[1]} / {event[2]} 条短片")
                self.bar["value"] = 100
                for control in [self.add, *self.options]:
                    control.configure(state="normal")
                self.update_controls()
                self.change.configure(state="normal")
                if self.finder_files and self.finder_timer is None:
                    self.finder_timer = self.root.after_idle(self.start_documents)
        if self.running:
            self.root.after(60, self.poll)

    def close(self):
        if self.running:
            self.closing = True
            self.stop.set()
            self.status.set("正在取消并清理临时文件")
            self.root.withdraw()
        else:
            self.root.destroy()


def main():
    if sys.platform == "win32":
        # Windowed executables can inherit a legacy code page when piped.
        for stream in (sys.stdout, sys.stderr):
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description="从图片生成拍立得 MP4")
    parser.add_argument("images", nargs="*", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--cli", action="store_true", help="批量生成后自动退出")
    parser.add_argument(
        "--fps", type=int, metavar="1–60", help="命令行导出帧率，默认 30"
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--merge", dest="merge", action="store_true", help="按参数顺序合成一条短片"
    )
    modes.add_argument(
        "--separate", dest="merge", action="store_false", help="每张图片生成一条"
    )
    parser.set_defaults(merge=None)
    parser.add_argument("--motion", choices=["lively", "gentle"], default="lively")
    parser.add_argument("--music", help="none、pluck、keys、retro，或本地音频路径")
    parser.add_argument("--music-volume", type=int, help="音乐音量（0–100）")
    parser.add_argument("--music-start", type=float, help="音乐起点（秒）")
    parser.add_argument("--music-end", type=float, help="音乐终点（秒）")
    parser.add_argument("--no-foley", action="store_true", help="关闭相机音效")
    args = parser.parse_args()
    if args.fps is not None and (not args.cli or not 1 <= args.fps <= 60):
        parser.error("--fps 适用于 --cli，取值为 1–60 的整数")
    music = Music() if args.cli else load_music()
    if args.music is not None:
        music = replace(music, source=args.music, start=0, end=None)
    for field, value in [
        ("volume", args.music_volume),
        ("start", args.music_start),
        ("end", args.music_end),
    ]:
        if value is not None:
            music = replace(music, **{field: value})
    if args.no_foley:
        music = replace(music, foley=False)
    try:
        music.validate()
    except ValueError as exc:
        parser.error(str(exc))
    if args.cli:
        if not args.images:
            parser.error("--cli 需要至少一张图片")
        from exporter import FPS, render_sequence

        failed = False
        jobs = [args.images] if args.merge else [[path] for path in args.images]
        for group in jobs:
            try:
                result = render_sequence(
                    group,
                    args.output_dir,
                    motion=args.motion,
                    music=music,
                    fps=args.fps or FPS,
                )
                if sys.stdout:
                    print(result)
            except Exception as exc:  # noqa: BLE001 -- show per-file or startup errors in the UI.
                if sys.stderr:
                    print(f"{group[0]}: {exc}", file=sys.stderr)
                failed = True
        return int(failed)
    root = tk.Tk()
    Maker(
        root, args.images, args.output_dir, args.merge is not False, args.motion, music
    )
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
