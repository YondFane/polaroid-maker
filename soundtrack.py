"""Local music selection, clip decoding, and stereo soundtrack mixing."""

import json
import math
import os
import subprocess
import sys
import time
import wave
from contextlib import ExitStack
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

import numpy as np

from native import CHILD_FLAGS, settings_directory

ASSETS = Path(__file__).resolve().parent / "assets"
PRESETS = {"pluck": "轻快拨弦", "keys": "温柔电钢", "retro": "复古律动"}
RATE = 48000
BLOCK = 48000


@dataclass(frozen=True)
class Music:
    source: str = "none"
    volume: int = 50
    start: float = 0
    end: float | None = None
    foley: bool = True

    def validate(self):
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("请选择一首配乐。")
        if type(self.volume) is not int or not 0 <= self.volume <= 100:
            raise ValueError("音乐音量应为 0 到 100。")
        if not math.isfinite(self.start) or self.start < 0:
            raise ValueError("起点应为大于等于 0 的秒数。")
        if self.end is not None and (
            not math.isfinite(self.end) or self.end <= self.start
        ):
            raise ValueError("终点应晚于起点，留空可播到曲末。")
        if type(self.foley) is not bool:
            raise ValueError("无效的相机音效选项。")

    def title(self):
        if self.source == "none":
            return "仅相机音效" if self.foley else "静音"
        return PRESETS.get(self.source, Path(self.source).name)

    def path(self):
        if self.source in PRESETS:
            return ASSETS / "music" / (self.source + ".flac")
        return Path(self.source).expanduser().resolve()


DEFAULT_MUSIC = Music()


def preference_path():
    return settings_directory() / "music.json"


def load_music():
    try:
        options = Music(**json.loads(preference_path().read_text(encoding="utf-8")))
        options.validate()
    except (OSError, ValueError, TypeError, OverflowError):
        return Music()
    return options


def save_music(music):
    target = preference_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(delete=False, dir=target.parent) as tmp:
        staged = Path(tmp.name)
    try:
        staged.write_text(
            json.dumps(asdict(music), ensure_ascii=False), encoding="utf-8"
        )
        os.replace(staged, target)
    finally:
        staged.unlink(missing_ok=True)


def ffmpeg_path():
    if getattr(sys, "frozen", False):
        return next((ASSETS.parent / "tools").glob("ffmpeg*.exe"))
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def decode_clip(target, settings, duration, cancelled):
    source = settings.path()
    if not source.is_file():
        raise ValueError(f"找不到音频文件：{source}")
    length = (
        duration
        if settings.end is None
        else min(duration, settings.end - settings.start)
    )
    command = [
        str(ffmpeg_path()),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        str(settings.start),
        "-i",
        str(source),
        "-map",
        "0:a:0",
        "-t",
        str(length),
        "-vn",
        "-ac",
        "2",
        "-ar",
        str(RATE),
        "-c:a",
        "pcm_f32le",
        "-f",
        "f32le",
        str(target),
    ]
    with target.with_suffix(".log").open("w+b") as log:
        proc = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=log,
            creationflags=CHILD_FLAGS,
        )
        try:
            while proc.poll() is None:
                if cancelled():
                    raise InterruptedError("已取消")
                time.sleep(0.06)
            if proc.returncode:
                log.seek(0)
                detail = log.read(1400).decode("utf-8", errors="replace").strip()
                raise ValueError(f"无法解码音频 {source.name}。{detail}")
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
    if target.stat().st_size < 8:
        raise ValueError(f"从 {settings.start:g} 秒起没有可用音频，请调整起点。")


def music_block(samples, positions, loop):
    if not loop:
        return samples[positions].copy()
    # Blend the tail into the head on subsequent passes; the first attack plays intact.
    overlap = min(round(0.024 * RATE), len(samples) // 4)
    period = len(samples) - overlap
    indices = positions % period
    result = samples[indices]
    blend = (positions >= period) & (indices < overlap)
    if blend.any():
        weight = ((indices[blend] + 0.5) / overlap)[:, None]
        result[blend] = (
            samples[period + indices[blend]] * (1 - weight) + result[blend] * weight
        )
    return result


def write_soundtrack(
    path, count, duration, settings=DEFAULT_MUSIC, cancelled=lambda: False
):
    settings.validate()
    total = round(duration * RATE)
    if settings.source == "none" and settings.foley:
        write_foley(path, count, duration)
        return
    with (
        TemporaryDirectory(dir=path.parent, prefix="mix-") as tmp,
        ExitStack() as files,
    ):
        raw = Path(tmp) / "music.f32"
        samples = None
        if settings.source != "none":
            decode_clip(raw, settings, duration, cancelled)
            samples = np.memmap(raw, dtype="<f4", mode="r").reshape(-1, 2)
            files.callback(samples._mmap.close)
        effects = None
        if settings.foley:
            foley_path = Path(tmp) / "foley.wav"
            write_foley(foley_path, count, duration)
            effects = files.enter_context(wave.open(str(foley_path), "rb"))
        with wave.open(str(path), "wb") as out:
            out.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
            for pos in range(0, total, BLOCK):
                if cancelled():
                    raise InterruptedError("已取消")
                size = min(BLOCK, total - pos)
                mixed = np.zeros((size, 2), dtype=np.float32)
                if samples is not None:
                    timeline = pos + np.arange(size)
                    music = music_block(samples, timeline, len(samples) < total)
                    fade = np.minimum(
                        1.0,
                        np.minimum(
                            timeline / (0.26 * RATE),
                            (total - 1 - timeline) / (0.85 * RATE),
                        ),
                    )
                    mixed += music * (fade * settings.volume / 100)[:, None]
                if effects is not None:
                    mixed += (
                        np.frombuffer(effects.readframes(size), dtype="<i2").reshape(
                            -1, 2
                        )
                        / 32768.0
                    )
                # Reserve headroom for shutter transients when the user's track is already loud.
                peak = np.abs(mixed)
                limited = np.sign(mixed) * (0.93 + 0.07 * np.tanh((peak - 0.93) / 0.07))
                mixed = np.where(peak > 0.93, limited, mixed)
                out.writeframesraw((mixed * 32767).astype("<i2").tobytes())


def write_foley(path, count, duration):
    from scene import FIRST_PRINT, PRINT_INTERVAL

    # Reuse the original foley, retiming the motor and paper sweep to each release.
    with wave.open(str(ASSETS / "shutter.wav"), "rb") as src:
        rate = src.getframerate()
        channels = src.getnchannels()
        samples = np.frombuffer(src.readframes(src.getnframes()), dtype="<i2").reshape(
            -1, channels
        )
    interval = round(PRINT_INTERVAL * rate)
    phrase = np.zeros((interval, channels), dtype=np.float32)
    for start, end, offset, length in [
        (1.20, 1.38, 0, 0.18),
        (1.38, 3.38, 0.18, 1.17),
        (3.46, 5.72, 1.35, 1.83),
    ]:
        clip = samples[round(start * rate) : round(end * rate)]
        positions = np.linspace(0, len(clip) - 1, round(length * rate))
        playhead = round(offset * rate)
        fade = np.minimum(1.0, np.minimum(positions, len(clip) - 1 - positions) / 120)
        for ch in range(channels):
            phrase[playhead : playhead + len(positions), ch] += (
                np.interp(positions, np.arange(len(clip)), clip[:, ch]) * fade
            )
    data = np.clip(phrase, -32768, 32767).astype("<i2").tobytes()
    lead = round((FIRST_PRINT - 0.18) * rate)
    rest = round(duration * rate) - lead - count * interval
    with wave.open(str(path), "wb") as output:
        output.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
        output.writeframesraw(bytes(lead * channels * 2))
        for _ in range(count):
            output.writeframesraw(data)
        output.writeframesraw(bytes(rest * channels * 2))
