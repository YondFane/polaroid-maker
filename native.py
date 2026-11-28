"""Small platform integrations used by the desktop window and exporter."""

import ctypes
import os
import subprocess
import sys
from pathlib import Path

IS_MAC = sys.platform == "darwin"
CHILD_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def settings_directory():
    if IS_MAC:
        return Path.home() / "Library" / "Application Support" / "PolaroidMaker"
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PolaroidMaker"


def show_video(path):
    if IS_MAC:
        subprocess.Popen(["/usr/bin/open", str(path)])
    else:
        os.startfile(path)


class PreviewPlayer:
    def __init__(self):
        self.process = None

    def play(self, path):
        if IS_MAC:
            self.process = subprocess.Popen(["/usr/bin/afplay", str(path)])
        else:
            import winsound

            winsound.PlaySound(
                str(path),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )

    def stop(self):
        if IS_MAC:
            if self.process is not None:
                if self.process.poll() is None:
                    self.process.terminate()
                self.process.wait()
                self.process = None
        else:
            import winsound

            winsound.PlaySound(None, 0)


def publish_new_file(source, target):
    if not IS_MAC:
        source.rename(target)
        return
    # Darwin's regular rename replaces existing paths. RENAME_EXCL also handles
    # destinations on volumes without hard-link support.
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(os.fsencode(source), os.fsencode(target), 0x00000004):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(target))
