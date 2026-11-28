"""Offline depth estimation and atomic MP4 export on Windows and macOS."""

import os
import subprocess
from functools import lru_cache
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory

import moderngl
import numpy as np
from PIL import Image, ImageOps

from native import CHILD_FLAGS, publish_new_file
from scene import ASSETS, HEIGHT, PRINT_INTERVAL, WIDTH, make_renderer
from soundtrack import DEFAULT_MUSIC, ffmpeg_path, write_soundtrack

FPS = 30
SECONDS = 8


def load_picture(path):
    with Image.open(path) as src:
        src.draft("RGB", (2560, 2560))
        photo = ImageOps.exif_transpose(src)
        photo.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
        if photo.has_transparency_data:
            rgba = photo.convert("RGBA")
            paper = Image.new("RGB", photo.size, "white")
            paper.paste(rgba, mask=rgba.getchannel("A"))
            return paper
        return photo.convert("RGB")


@lru_cache(maxsize=1)
def depth_session():
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = min(6, os.cpu_count() or 1)
    options.inter_op_num_threads = 1
    return ort.InferenceSession(
        str(ASSETS / "depth-small-q8.onnx"), options, providers=["CPUExecutionProvider"]
    )


def estimate_depth(photo):
    session = depth_session()
    # Edge padding preserves the source aspect ratio inside the model's square input.
    side = 518
    factor = side / max(photo.size)
    w, h = [max(1, round(v * factor)) for v in photo.size]
    pixels = (
        np.asarray(photo.resize((w, h), Image.Resampling.BICUBIC), dtype=np.float32)
        / 255
    )
    x = (side - w) // 2
    y = (side - h) // 2
    pixels = np.pad(pixels, ((y, side - h - y), (x, side - w - x), (0, 0)), mode="edge")
    pixels -= np.float32([0.485, 0.456, 0.406])
    pixels /= np.float32([0.229, 0.224, 0.225])
    tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])
    (result,) = session.run(None, {session.get_inputs()[0].name: tensor})
    depth = Image.fromarray(np.squeeze(result)).resize(
        (side, side), Image.Resampling.BILINEAR
    )
    values = np.asarray(depth.crop((x, y, x + w, y + h)), dtype=np.float32)
    low, high = np.percentile(values, (2, 98))
    if not np.isfinite([low, high]).all() or high - low < 0.0001:
        return Image.new("L", (w, h), 0)
    return Image.fromarray(np.uint8(255 * np.clip((values - low) / (high - low), 0, 1)))


def publish(staged, directory, stem):
    for number in count(1):
        suffix = "" if number == 1 else f" ({number})"
        output = directory / f"{stem}_拍立得{suffix}.mp4"
        try:
            publish_new_file(staged, output)
        except FileExistsError:
            continue
        return output


def render_video(
    source,
    output_dir=None,
    progress=lambda percent, text: None,
    cancelled=lambda: False,
    motion="lively",
    music=DEFAULT_MUSIC,
):
    return render_sequence([source], output_dir, progress, cancelled, motion, music)


def render_sequence(
    sources,
    output_dir=None,
    progress=lambda percent, text: None,
    cancelled=lambda: False,
    motion="lively",
    music=DEFAULT_MUSIC,
    fps=FPS,
):
    sources = tuple(Path(source).resolve() for source in sources)
    if not sources:
        raise ValueError("请先选择图片")
    if motion not in {"gentle", "lively"}:
        raise ValueError("未知的动效强度")
    if not isinstance(fps, int) or not 1 <= fps <= 60:
        raise ValueError("帧率必须是 1–60 之间的整数")
    count = len(sources)
    directory = Path(output_dir) if output_dir else sources[0].parent
    directory.mkdir(exist_ok=True, parents=True)
    total = round(fps * (SECONDS + (count - 1) * PRINT_INTERVAL))
    duration = total / fps
    progress(1, "正在准备相纸")

    def load_photo(index):
        if cancelled():
            raise InterruptedError("已取消")
        path = sources[index]
        progress(
            5 + 89 * frame_index / total,
            f"正在分析第 {index + 1}/{count} 张 · {path.name}",
        )
        try:
            picture = load_picture(path)
        except (OSError, ValueError) as exc:
            raise ValueError(f"无法读取图片 {path.name}。{exc}") from exc
        return picture, estimate_depth(picture)

    # The staged file is on the destination volume, so a completed video appears in one rename.
    with TemporaryDirectory(prefix=".polaroid-", dir=directory) as staging:
        staged = Path(staging) / "video.mp4"
        errors = Path(staging) / "encoder.log"
        try:
            ctx = moderngl.create_standalone_context(require=330)
        except Exception as exc:
            raise RuntimeError(
                "显卡无法启动 OpenGL 3.3，请更新显卡驱动后重试。"
            ) from exc
        try:
            soundtrack = Path(staging) / "sequence.wav"
            progress(2, "正在准备声音")
            write_soundtrack(soundtrack, count, duration, music, cancelled)
            frame = make_renderer(ctx, count, load_photo, motion)
            cmd = [
                str(ffmpeg_path()),
                "-hide_banner",
                "-loglevel",
                "error",
                "-nostdin",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                f"{WIDTH}x{HEIGHT}",
                "-r",
                str(fps),
                "-i",
                "pipe:0",
                "-i",
                str(soundtrack),
                "-vf",
                "vflip,scale=out_color_matrix=bt709,format=yuv420p",
                "-c:v",
                "libx264",
                "-threads",
                "6",
                "-preset",
                "fast",
                "-crf",
                "17",
                "-color_primaries",
                "bt709",
                "-color_trc",
                "bt709",
                "-colorspace",
                "bt709",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-movflags",
                "+faststart",
                "-t",
                str(duration),
                str(staged),
            ]
            with errors.open("wb") as log:
                encoder = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=log,
                    creationflags=CHILD_FLAGS,
                )
                try:
                    for frame_index in range(total):
                        if cancelled():
                            raise InterruptedError("已取消")
                        encoder.stdin.write(frame(frame_index / fps))
                        if frame_index % 8 == 0:
                            progress(5 + 89 * frame_index / total, "正在生成视频")
                    encoder.stdin.close()
                    progress(97, "正在保存 MP4")
                    if encoder.wait():
                        raise BrokenPipeError
                except BrokenPipeError as exc:
                    detail = errors.read_text(encoding="utf8", errors="replace").strip()
                    raise RuntimeError("视频编码失败。" + detail[-700:]) from exc
                finally:
                    if encoder.poll() is None:
                        encoder.kill()
                    encoder.wait()
                    if not encoder.stdin.closed:
                        encoder.stdin.close()
        finally:
            ctx.release()
        if cancelled():
            raise InterruptedError("已取消")
        stem = sources[0].stem + ("_合辑" if count > 1 else "")
        output = publish(staged, directory, stem)
    progress(100, "已生成")
    return output
