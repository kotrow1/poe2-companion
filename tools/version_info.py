"""Сведения о версии для exe (свойства файла в Windows: название, автор, версия) — для PyInstaller --version-file.
Версия берётся из updater.VERSION. Запуск: python tools/version_info.py version_info.txt"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from updater import VERSION  # noqa: E402

TEMPLATE = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
                    date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'kotrow'),
      StringStruct('FileDescription', 'PoE2 Companion - act helper and stash value for Path of Exile 2'),
      StringStruct('FileVersion', '{v}'),
      StringStruct('InternalName', 'PoE2Companion'),
      StringStruct('LegalCopyright', '(c) kotrow'),
      StringStruct('OriginalFilename', 'PoE2Companion.exe'),
      StringStruct('ProductName', 'PoE2 Companion'),
      StringStruct('ProductVersion', '{v}'),
      StringStruct('Comments', 'https://github.com/kotrow1/poe2-companion')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def render(version=VERSION):
    nums = [int(x) for x in (version.split(".") + ["0"] * 4)[:4]]
    return TEMPLATE.format(t=tuple(nums), v=version)


if __name__ == "__main__":
    with open(sys.argv[1] if len(sys.argv) > 1 else "version_info.txt", "w", encoding="utf-8") as f:
        f.write(render())
