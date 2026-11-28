"""Exercise a release bundle on its target operating system before publishing it."""

import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path


def probe(app, directory):
    sys.path.insert(0, str(app))
    import tkinter

    import moderngl
    from PIL import Image, ImageDraw

    from exporter import estimate_depth
    from soundtrack import Music, ffmpeg_path, write_soundtrack

    print("Tcl", tkinter.Tcl().eval("info patchlevel"))
    photo = Image.new("RGB", (320, 400), "#afced9")
    draw = ImageDraw.Draw(photo)
    draw.ellipse((75, 105, 245, 275), fill="#d5817b")
    photo.save(directory / "photo.png")
    depth = estimate_depth(photo)
    assert (
        depth.width and depth.height and depth.getextrema()[1] > depth.getextrema()[0]
    )
    wav = directory / "mix.wav"
    write_soundtrack(wav, 1, 8, Music("pluck", 50))
    ffmpeg = str(ffmpeg_path())
    subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(wav), "-f", "null", "-"], check=True
    )
    try:
        ctx = moderngl.create_standalone_context(require=330)
    except Exception as exc:  # noqa: BLE001 -- the remote VM may lack a graphics driver.
        renderer = None
        print("No OpenGL 3.3 context on this runner:", exc)
    else:
        renderer = ctx.info["GL_RENDERER"]
        print("OpenGL renderer:", renderer)
        ctx.release()
    (directory / "probe.json").write_text(
        json.dumps({"renderer": renderer, "ffmpeg": ffmpeg}), encoding="utf-8"
    )


def install_mac_package(package, destination):
    if package.suffix == ".dmg":
        mount = destination / "volume"
        mount.mkdir()
        subprocess.run(["/usr/bin/hdiutil", "verify", package], check=True)
        subprocess.run(
            [
                "/usr/bin/hdiutil",
                "attach",
                "-readonly",
                "-nobrowse",
                "-mountpoint",
                mount,
                package,
            ],
            check=True,
        )
        try:
            assert (mount / "Applications").readlink() == Path("/Applications")
            (app,) = mount.glob("*.app")
            subprocess.run(["/usr/bin/ditto", app, destination / app.name], check=True)
        finally:
            subprocess.run(["/usr/bin/hdiutil", "detach", mount], check=True)
    else:
        subprocess.run(["/usr/bin/ditto", "-x", "-k", package, destination], check=True)
    (installed,) = destination.glob("*.app")
    return installed


def verify(package):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        if sys.platform == "darwin":
            contents = install_mac_package(package, tmp) / "Contents"
            app = contents / "Resources" / "app"
            runtime = contents / "Resources" / "runtime"
            python = runtime / "bin" / "python3.12"
            executable = contents / "MacOS" / "PolaroidMaker"
            env.update(
                PYTHONHOME=str(runtime),
                TCL_LIBRARY=str(runtime / "lib/tcl9.0"),
                TK_LIBRARY=str(runtime / "lib/tk9.0"),
            )
            arch = "arm64" if package.stem.endswith("arm64") else "x86_64"
            assert platform.machine() == arch, f"Expected a native {arch} test runner"
        else:
            python = Path(sys.executable)
            executable = package
            app = Path(__file__).resolve().parents[1]
        print("Checking the packaged launcher.", flush=True)
        subprocess.run(
            [str(executable), "--help"],
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=120,
        )
        print("Checking the model, audio and graphics driver.", flush=True)
        subprocess.run(
            [
                str(python),
                "-s",
                str(Path(__file__).resolve()),
                "--probe",
                str(app),
                str(tmp),
            ],
            env=env,
            check=True,
            timeout=180,
        )
        result = json.loads((tmp / "probe.json").read_text(encoding="utf-8"))
        renderer = result["renderer"]
        if renderer is None:
            print(
                "::notice::Native startup, model inference and audio decoding passed. Video rendering requires an OpenGL-capable host."
            )
            return
        # CPU rasterizers can take several seconds for each full-resolution frame.
        # Exercise the entire animation timeline through the native executable.
        software = any(
            s in renderer.lower()
            for s in ("software", "llvmpipe", "softpipe", "swiftshader", "basic render")
        )
        fps = 1 if software else 30
        print(f"Verifying an eight-second 1080x1920 export at {fps} fps.", flush=True)
        subprocess.run(
            [
                str(executable),
                "--cli",
                "--fps",
                str(fps),
                "--music",
                "pluck",
                "--output-dir",
                str(tmp),
                str(tmp / "photo.png"),
            ],
            env=env,
            check=True,
            timeout=360,
        )
        (video,) = tmp.glob("*.mp4")
        cmd = [
            result["ffmpeg"],
            "-v",
            "info",
            "-i",
            str(video),
            "-map",
            "0:v",
            "-map",
            "0:a",
            "-f",
            "null",
            "-",
        ]
        log = subprocess.run(
            cmd, capture_output=True, check=True, timeout=120
        ).stderr.decode("utf-8", "replace")
        assert all(
            s in log for s in ("1080x1920", "00:00:08.00", f" {fps} fps", "Audio: aac")
        )
        print(
            "Packaged app rendered and decoded an eight-second 1080x1920 video with AAC audio."
        )


if __name__ == "__main__":
    if sys.argv[1] == "--probe":
        probe(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        verify(Path(sys.argv[1]).resolve())
