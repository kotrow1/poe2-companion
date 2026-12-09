"""Распознавание текста Windows (встроенный OCR, английский) — для подсказки при наведении.
Только на Windows; на других системах ocr_lines поднимает ImportError."""
import asyncio

import cv2
import numpy as np

_ENGINE = {}


class WinOCR:
    """Движок Windows OCR создаётся один раз (каждый раз заново — медленно)."""

    def __init__(self, lang="en-US"):
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter
        if not OcrEngine.is_language_supported(Language(lang)):
            raise RuntimeError(f"Windows OCR language pack {lang} is not installed")
        self.engine = OcrEngine.try_create_from_language(Language(lang))
        self.DataWriter, self.SoftwareBitmap, self.fmt = DataWriter, SoftwareBitmap, BitmapPixelFormat.RGBA8
        self.loop = asyncio.new_event_loop()

    async def _run(self, op):
        return await op

    def lines(self, bgr):
        """Кадр BGR -> [строки текста]. Светлый текст на тёмном: серый, крупнее, контраст, инверсия."""
        g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        g = cv2.resize(g, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_LINEAR)
        g = 255 - cv2.normalize(g, None, 0, 255, cv2.NORM_MINMAX)
        rgba = cv2.cvtColor(g, cv2.COLOR_GRAY2RGBA)
        w = self.DataWriter()
        w.write_bytes(rgba.tobytes())
        sb = self.SoftwareBitmap.create_copy_from_buffer(w.detach_buffer(), self.fmt, rgba.shape[1], rgba.shape[0])
        res = self.loop.run_until_complete(self._run(self.engine.recognize_async(sb)))
        return [line.text for line in res.lines]


def ocr_lines(bgr, lang="en-US"):
    if lang not in _ENGINE:
        _ENGINE[lang] = WinOCR(lang)
    return _ENGINE[lang].lines(bgr)
