from pathlib import Path
import imageio_ffmpeg
from PyInstaller.utils.hooks import collect_dynamic_libs

root = Path(SPECPATH)
extra_binaries = [(imageio_ffmpeg.get_ffmpeg_exe(), "tools")]
extra_binaries.extend(collect_dynamic_libs("onnxruntime"))
a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)], binaries=extra_binaries,
    datas=[(str(root / "assets"), "assets")],
    hiddenimports=["glcontext.wgl"],
    excludes=["matplotlib", "scipy", "torch", "IPython", "pytest", "onnx", "imageio_ffmpeg"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="拍立得生成器", console=False, upx=False,
    icon=str(root / "assets" / "app.ico"),
)
