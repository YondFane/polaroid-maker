"""Assemble a self-contained macOS application from native CPython and wheels."""

import argparse
import hashlib
import io
import os
import platform
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VERSION = "1.0.1"
APP = "拍立得生成器.app/Contents/"
RUNTIME = "Resources/runtime/"
SITE = RUNTIME + "lib/python3.12/site-packages/"
PYTHON_RELEASE = "20260623"
RUNTIME_HASH = {
    "arm64": "41df7d3ae4757e84b97874f76d634268456aaa271740d33f968d826374998fb7",
    "x86_64": "a6bbea996c5f14eb55ab275889d2df45408deec504b4a7219d7b59c045b2555e",
}
PACKAGES = (
    "numpy==2.2.6",
    "Pillow==12.0.0",
    "onnxruntime==1.22.1",
    "moderngl==5.12.0",
    "glcontext==3.0.0",
    "imageio-ffmpeg==0.6.0",
)


def fetch_runtime(cache, arch):
    target = "aarch64" if arch == "arm64" else arch
    name = f"cpython-3.12.13+{PYTHON_RELEASE}-{target}-apple-darwin-install_only_stripped.tar.gz"
    archive = cache / name
    if not archive.is_file():
        url = (
            "https://github.com/astral-sh/python-build-standalone/releases/download/"
            + PYTHON_RELEASE
            + "/"
            + name.replace("+", "%2B")
        )
        with urllib.request.urlopen(url, timeout=120) as src, archive.open("wb") as out:
            shutil.copyfileobj(src, out)
    with archive.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != RUNTIME_HASH[arch]:
            raise ValueError(f"Python distribution checksum mismatch: {archive}")
    return archive


def bundle(arch, cache, dest, zig, version=DEFAULT_VERSION):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a numeric major.minor.patch version")
    cache.mkdir(parents=True, exist_ok=True)
    dest.mkdir(parents=True, exist_ok=True)
    archive = fetch_runtime(cache, arch)
    wheels = cache / ("wheels-" + arch)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "--disable-pip-version-check",
            "download",
            "-q",
            "--only-binary=:all:",
            "--implementation",
            "cp",
            "--python-version",
            "312",
            "--abi",
            "cp312",
            "--platform",
            "macosx_13_0_" + arch,
            "--dest",
            str(wheels),
            *PACKAGES,
        ],
        check=True,
    )
    target = "aarch64" if arch == "arm64" else arch
    launcher = cache / ("launcher-" + target)
    if sys.platform == "darwin" and platform.machine() == arch:
        compiler = ["xcrun", "clang", "-arch", arch, "-mmacosx-version-min=13.3"]
    else:
        compiler = [zig, "cc", "-target", target + "-macos.13.3"]
    subprocess.run(
        [
            *compiler,
            "-Os",
            "-Wl,-rpath,@executable_path/../Resources/runtime/lib",
            "-o",
            str(launcher),
            str(ROOT / "packaging" / "mac_launcher.c"),
        ],
        check=True,
    )

    with tempfile.NamedTemporaryFile(dir=dest, delete=False, suffix=".part") as tmp:
        staged = Path(tmp.name)
    try:
        with zipfile.ZipFile(
            staged, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5
        ) as output:

            def add(path, data, permissions=0o644):
                info = zipfile.ZipInfo(APP + path)
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | permissions) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                output.writestr(info, data, compresslevel=5)

            info = {
                "CFBundleExecutable": "PolaroidMaker",
                "CFBundleIdentifier": "local.polaroidmaker.desktop",
                "CFBundleName": "拍立得生成器",
                "CFBundleDisplayName": "拍立得生成器",
                "CFBundlePackageType": "APPL",
                "CFBundleInfoDictionaryVersion": "6.0",
                "CFBundleShortVersionString": version,
                "CFBundleVersion": version,
                "CFBundleIconFile": "PolaroidMaker.icns",
                "LSMinimumSystemVersion": "13.3",
                "NSHighResolutionCapable": True,
                "CFBundleDevelopmentRegion": "zh_CN",
                "CFBundleDocumentTypes": [
                    {
                        "CFBundleTypeName": "图片",
                        "CFBundleTypeRole": "Viewer",
                        "LSHandlerRank": "Alternate",
                        "LSItemContentTypes": [
                            "public.jpeg",
                            "public.png",
                            "org.webmproject.webp",
                            "public.tiff",
                            "com.microsoft.bmp",
                        ],
                        "CFBundleTypeExtensions": [
                            "jpg",
                            "jpeg",
                            "png",
                            "webp",
                            "bmp",
                            "tif",
                            "tiff",
                        ],
                    }
                ],
            }
            add("Info.plist", plistlib.dumps(info))
            add("PkgInfo", b"APPL????")
            add("MacOS/PolaroidMaker", launcher.read_bytes(), 0o755)
            icon = io.BytesIO()
            with Image.open(ROOT / "assets" / "app.ico") as im:
                im.convert("RGBA").save(icon, format="ICNS")
            add("Resources/PolaroidMaker.icns", icon.getvalue())
            for name in (
                "main.py",
                "scene.py",
                "native.py",
                "exporter.py",
                "music_dialog.py",
                "soundtrack.py",
            ):
                add("Resources/app/" + name, (ROOT / name).read_bytes())
            for file in sorted((ROOT / "assets").rglob("*")):
                if file.is_file():
                    add(
                        "Resources/app/" + file.relative_to(ROOT).as_posix(),
                        file.read_bytes(),
                    )
            with tarfile.open(archive) as runtime:
                for member in runtime:
                    rel = PurePosixPath(member.name).relative_to("python")
                    if member.isdir() or member.issym() or not member.isfile():
                        continue
                    # Keep the native interpreter and its libraries, scripts, licenses, and data.
                    if (
                        rel.parts[0] in {"include", "bin"}
                        and str(rel) != "bin/python3.12"
                    ):
                        continue
                    add(
                        RUNTIME + str(rel),
                        runtime.extractfile(member).read(),
                        0o755 if member.mode & 0o111 else 0o644,
                    )
            for wheel in sorted(wheels.glob("*.whl")):
                if wheel.name.startswith("pyreadline3-"):
                    continue  # pip may evaluate this dependency marker on the Windows build host.
                with zipfile.ZipFile(wheel) as package:
                    for member in package.infolist():
                        if member.is_dir():
                            continue
                        rel = PurePosixPath(member.filename)
                        path = SITE + str(rel)
                        if rel.parts[0].endswith(".data"):
                            section = rel.parts[1]
                            prefix = {
                                "purelib": SITE,
                                "platlib": SITE,
                                "data": RUNTIME,
                                "scripts": RUNTIME + "bin/",
                                "headers": RUNTIME + "include/",
                            }[section]
                            path = prefix + "/".join(rel.parts[2:])
                        executable = bool(
                            (member.external_attr >> 16) & 0o111
                        ) or rel.name.startswith("ffmpeg-macos-")
                        add(path, package.read(member), 0o755 if executable else 0o644)
        label = "Apple芯片" if arch == "arm64" else "Intel"
        final = dest / f"拍立得生成器-macOS-{label}.zip"
        os.replace(staged, final)
        return final
    finally:
        staged.unlink(missing_ok=True)


def create_dmg(archive):
    final = archive.with_suffix(".dmg")
    with tempfile.TemporaryDirectory(dir=final.parent) as tmp:
        source = Path(tmp) / "volume"
        source.mkdir()
        subprocess.run(["/usr/bin/ditto", "-x", "-k", archive, source], check=True)
        (source / "Applications").symlink_to("/Applications", target_is_directory=True)
        image = Path(tmp) / "installer.dmg"
        subprocess.run(
            [
                "/usr/bin/hdiutil",
                "create",
                "-srcfolder",
                source,
                "-volname",
                "拍立得生成器",
                "-fs",
                "HFS+",
                "-format",
                "UDZO",
                "-o",
                image,
            ],
            check=True,
        )
        image.replace(final)
    return final


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("arch", choices=["arm64", "x86_64"])
    p.add_argument(
        "--cache", type=Path, default=Path(tempfile.gettempdir()) / "polaroid-mac-cross"
    )
    p.add_argument("--output", type=Path, default=ROOT / "发行版")
    p.add_argument("--zig", default="zig")
    p.add_argument("--version", default=DEFAULT_VERSION)
    p.add_argument(
        "--dmg",
        action="store_true",
        help="Also create a drag-install disk image on macOS",
    )
    args = p.parse_args()
    if args.dmg and sys.platform != "darwin":
        p.error("--dmg requires hdiutil on macOS")
    archive = bundle(args.arch, args.cache, args.output, args.zig, args.version)
    print(archive)
    if args.dmg:
        print(create_dmg(archive))
