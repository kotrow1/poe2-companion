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

    def _recognize(self, bgr, invert=True, scale=1.5):
        g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        g = cv2.resize(g, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
        g = cv2.normalize(g, None, 0, 255, cv2.NORM_MINMAX)
        if invert:
            g = 255 - g
        rgba = cv2.cvtColor(g, cv2.COLOR_GRAY2RGBA)
        w = self.DataWriter()
        w.write_bytes(rgba.tobytes())
        sb = self.SoftwareBitmap.create_copy_from_buffer(w.detach_buffer(), self.fmt, rgba.shape[1], rgba.shape[0])
        return self.loop.run_until_complete(self._run(self.engine.recognize_async(sb)))

    def lines(self, bgr):
        """Кадр BGR -> [строки текста]. Светлый текст на тёмном: серый, крупнее, контраст, инверсия."""
        return [line.text for line in self._recognize(bgr).lines]

    def boxes(self, bgr, scale=1.5):
        """Кадр BGR (тёмный текст на светлом, как панель наград) -> [(текст, x, y, w, h)] в пикселях кадра."""
        out = []
        for line in self._recognize(bgr, invert=False, scale=scale).lines:
            rs = [w.bounding_rect for w in line.words]
            if not rs:
                continue
            x0, y0 = min(r.x for r in rs), min(r.y for r in rs)
            x1, y1 = max(r.x + r.width for r in rs), max(r.y + r.height for r in rs)
            out.append((line.text, x0 / scale, y0 / scale, (x1 - x0) / scale, (y1 - y0) / scale))
        return out


def ocr_boxes(bgr, lang="en-US"):
    if lang not in _ENGINE:
        _ENGINE[lang] = WinOCR(lang)
    return _ENGINE[lang].boxes(bgr)


def ocr_lines(bgr, lang="en-US"):
    if lang not in _ENGINE:
        _ENGINE[lang] = WinOCR(lang)
    return _ENGINE[lang].lines(bgr)
