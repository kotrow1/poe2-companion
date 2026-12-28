"""Обновление программы из выпусков GitHub (без Windows, можно тестировать где угодно).

Выпуск = тег vX.Y.Z + GitHub Release (создаёт .github/workflows/release.yml по тегу).
Программа берёт последний выпуск, сравнивает с VERSION и при необходимости скачивает архив
исходников тега и раскладывает его поверх своей папки. data/ и config.json не трогаются,
заменённые файлы складываются в backup/.
"""
import hashlib
import io
import json
import os
import re
import shutil
import urllib.error
import urllib.request
import sys
import zipfile

from i18n import t
from paths import APP_DIR, FROZEN

VERSION = "0.10.3"
REPO = "kotrow1/poe2-companion"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DONATE_URL = "https://www.donationalerts.com/r/kotrow1"     # «Buy me a coffee» (DonationAlerts автора)
RELEASES_URL = f"https://github.com/{REPO}/releases"
ISSUES_URL = f"https://github.com/{REPO}/issues/new"
EXE_NAME = "PoE2Companion.exe"                    # файл в выпуске для собранной версии
# что в папке программы обновление не трогает: пользовательское и служебное
KEEP = {"config.json", "notes.json", "splits.json", "prices", "stash_debug", "learned_slots.json", "slot_maps.json", "backup", ".git", "__pycache__"}
REQUIRED = ("app.py", "updater.py", "i18n.py", "paths.py", "stash.py", "stashscan.py", "stashwatch.py", "stashwin.py", "hover.py", "ocr.py", "overlay.py")    # без них архив — не наш выпуск
HEADERS = {"User-Agent": "poe2-companion-updater", "Accept": "application/vnd.github+json"}
MAX_ZIP = 20 * 1024 * 1024
MAX_EXE = 200 * 1024 * 1024


class UpdateError(Exception):
    pass


def parse_version(text):
    nums = re.findall(r"\d+", text or "")
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - len(nums[:3]))


def is_newer(remote, local=None):
    return parse_version(remote) > parse_version(local or VERSION)


def _get(url, timeout, limit=MAX_ZIP, accept=None, progress=None):
    """progress(получено, всего) — по ходу скачивания (всего = 0, если сервер не сказал размер)."""
    req = urllib.request.Request(url, headers=dict(HEADERS, **({"Accept": accept} if accept else {})))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if progress is None:
                return r.read(limit + 1)
            total = int(r.headers.get("Content-Length") or 0)
            buf = bytearray()
            while len(buf) <= limit:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                buf += chunk
                progress(len(buf), total)
            return bytes(buf)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError(t("выпусков не найдено (репозиторий закрыт или выпусков ещё нет)"))
        if e.code == 403:
            raise UpdateError(t("GitHub временно ограничил запросы, попробуй позже"))
        raise UpdateError(t("GitHub ответил {code}", code=e.code))
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError(t("нет связи с GitHub ({e})", e=getattr(e, "reason", e)))


def check(timeout=10):
    """Последний выпуск: {'version', 'tag', 'notes', 'url', 'zip', 'exe', 'exe_sha256'}."""
    try:
        data = json.loads(_get(API_LATEST, timeout))
    except ValueError:
        raise UpdateError(t("непонятный ответ GitHub"))
    tag = data.get("tag_name") or ""
    if not tag or not data.get("zipball_url"):
        raise UpdateError(t("в выпуске нет тега или архива"))
    exe = next((a for a in data.get("assets") or [] if a.get("name") == EXE_NAME), {})
    digest = exe.get("digest") or ""
    return {"version": tag.lstrip("vV"), "tag": tag, "notes": data.get("body") or "",
            "url": data.get("html_url") or RELEASES_URL, "zip": data["zipball_url"],
            "exe": exe.get("browser_download_url", ""),
            "exe_sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else ""}


def is_git_checkout(app_dir=APP_DIR):
    """Папка — клон git: такую обновляют через git pull, сами файлы не перезаписываем."""
    return os.path.isdir(os.path.join(app_dir, ".git"))


def _members(zf):
    """Файлы архива GitHub (в нём одна верхняя папка owner-repo-sha/) -> {отн. путь: имя в архиве}."""
    out = {}
    for name in zf.namelist():
        if name.endswith("/"):
            continue
        parts = name.replace("\\", "/").split("/")[1:]
        if not parts or any(p in ("", ".", "..") or ":" in p for p in parts):
            continue                                   # пустые и подозрительные пути пропускаем
        if parts[0] in KEEP:
            continue
        out["/".join(parts)] = name
    return out


def install_zip(blob, app_dir=APP_DIR, backup_name="prev"):
    """Разложить архив выпуска поверх app_dir. Возвращает число записанных файлов."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise UpdateError(t("скачанный архив повреждён"))
    files = _members(zf)
    missing = [f for f in REQUIRED if f not in files]
    if missing:
        raise UpdateError(t("в архиве нет {files}", files=", ".join(missing)))
    root = os.path.realpath(app_dir)
    backup = os.path.join(root, "backup", backup_name)
    shutil.rmtree(backup, ignore_errors=True)
    written = 0
    for rel, name in sorted(files.items()):
        dst = os.path.realpath(os.path.join(root, *rel.split("/")))
        if not dst.startswith(root + os.sep):
            continue
        data = zf.read(name)
        if os.path.isfile(dst):
            with open(dst, "rb") as f:
                if f.read() == data:
                    continue
            bk = os.path.join(backup, *rel.split("/"))
            os.makedirs(os.path.dirname(bk), exist_ok=True)
            shutil.copy2(dst, bk)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".new"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, dst)
        written += 1
    return written


def install_exe(info, exe_path=None, timeout=120, progress=None):
    """Собранная версия: скачать новый exe и поставить на место текущего. Работающий exe Windows
    переименовать даёт: текущий -> .old (удаляется при следующем запуске), новый -> на его место."""
    exe_path = exe_path or sys.executable
    if not info.get("exe"):
        raise UpdateError(t("в выпуске нет {name}", name=EXE_NAME))
    blob = _get(info["exe"], timeout, limit=MAX_EXE, accept="application/octet-stream", progress=progress)
    if len(blob) > MAX_EXE or not blob.startswith(b"MZ"):
        raise UpdateError(t("скачанный файл — не программа Windows"))
    if info.get("exe_sha256") and hashlib.sha256(blob).hexdigest() != info["exe_sha256"]:
        raise UpdateError(t("скачанный файл повреждён (не совпала контрольная сумма)"))
    new, old = exe_path + ".new", exe_path + ".old"
    with open(new, "wb") as f:
        f.write(blob)
    try:
        if os.path.exists(old):
            os.remove(old)
        os.replace(exe_path, old)
        os.replace(new, exe_path)
    except OSError as e:
        if not os.path.exists(exe_path) and os.path.exists(old):
            os.replace(old, exe_path)                 # вернуть как было
        raise UpdateError(t("не удалось заменить программу: {e}", e=e))
    return 1


def cleanup_old_exe(exe_path=None):
    """После обновления exe: убрать прежнюю копию (.old), когда она уже не запущена."""
    exe_path = exe_path or sys.executable
    for p in (exe_path + ".old", exe_path + ".new"):
        try:
            if os.path.exists(p):
                os.remove(p)
        except OSError:
            pass


def restart_exe(exe_path=None):
    """Запустить (новый) exe отдельным процессом. Своя распаковка PyInstaller: иначе новый процесс взял бы папку
    _MEI текущего, а она исчезнет, когда текущий закроется."""
    import subprocess
    exe_path = exe_path or sys.executable
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_MEI", "_PYI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([exe_path], cwd=os.path.dirname(exe_path), env=env, close_fds=True, creationflags=flags)


def install(info, app_dir=APP_DIR, timeout=60, progress=None):
    if FROZEN:
        return install_exe(info, timeout=max(timeout, 120), progress=progress)
    if is_git_checkout(app_dir):
        raise UpdateError(t("папка программы — клон git, обнови через git pull"))
    blob = _get(info["zip"], timeout)
    if len(blob) > MAX_ZIP:
        raise UpdateError(t("архив выпуска слишком большой"))
    return install_zip(blob, app_dir, backup_name=VERSION)
