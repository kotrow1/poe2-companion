"""Папка программы: рядом с app.py, а в собранном .exe — рядом с exe (не во временной папке PyInstaller).
Там лежат data/, config.json, backup/."""
import os
import webbrowser
import subprocess
import sys

FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))


def show_in_folder(path):
    """Открыть папку в Проводнике с выделенным файлом (чтобы его можно было отправить), иначе просто папку."""
    try:
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            return
    except OSError:
        pass
    webbrowser.open("file://" + os.path.dirname(os.path.abspath(path)))
