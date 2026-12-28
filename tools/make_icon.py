"""Иконка PoE2 Companion (своя, без ассетов игры): тёмный скруглённый квадрат, золотое кольцо, синий кристалл,
зелёная стрелка «дорожает». Малые размеры (≤ 32) — без стрелки и насечек. Запуск: python tools/make_icon.py data"""
import sys, math
from PIL import Image, ImageDraw, ImageFilter, ImageChops
N = 1024
def lerp(a, b, t): return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))
def vgrad(size, top, bot):
    g = Image.new("RGBA", size)
    d = ImageDraw.Draw(g)
    for y in range(size[1]):
        d.line([(0, y), (size[0], y)], fill=lerp(top, bot, y / (size[1] - 1)))
    return g
def rgrad(size, c_in, c_out, center, radius):
    g = Image.new("RGBA", size, c_out)
    px = g.load()
    cx, cy = center
    for y in range(size[1]):
        for x in range(size[0]):
            t = min(1.0, math.hypot(x - cx, y - cy) / radius)
            px[x, y] = lerp(c_in, c_out, t)
    return g

def draw(simple):
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    # фон
    mask = Image.new("L", (N, N), 0)
    ImageDraw.Draw(mask).rounded_rectangle([24, 24, N - 24, N - 24], radius=210, fill=255)
    bg = vgrad((N, N), (38, 46, 62, 255), (16, 19, 26, 255))
    img.paste(bg, (0, 0), mask)
    # мягкое свечение за монетой
    glow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([200, 200, N - 200, N - 200], fill=(94, 163, 232, 120))
    glow = glow.filter(ImageFilter.GaussianBlur(70))
    img = Image.alpha_composite(img, Image.composite(glow, Image.new("RGBA", (N, N)), mask))
    # золотое кольцо
    c, R, r = N // 2, (400 if simple else 360), (300 if simple else 292)
    ring = rgrad((N, N), (255, 226, 140, 255), (176, 112, 30, 255), (c - 140, c - 170), 620)
    rm = Image.new("L", (N, N), 0)
    d = ImageDraw.Draw(rm)
    d.ellipse([c - R, c - R, c + R, c + R], fill=255)
    d.ellipse([c - r, c - r, c + r, c + r], fill=0)
    img.paste(ring, (0, 0), rm)
    # тонкие тёмные кромки кольца
    d = ImageDraw.Draw(img)
    d.ellipse([c - R, c - R, c + R, c + R], outline=(90, 56, 14, 255), width=10)
    d.ellipse([c - r, c - r, c + r, c + r], outline=(90, 56, 14, 255), width=10)
    # насечки на кольце
    for i in range(0 if simple else 24):
        a = i * math.pi * 2 / 24
        x1, y1 = c + math.cos(a) * (r + 18), c + math.sin(a) * (r + 18)
        x2, y2 = c + math.cos(a) * (R - 18), c + math.sin(a) * (R - 18)
        d.line([(x1, y1), (x2, y2)], fill=(150, 96, 24, 150), width=6)
    # тёмная середина
    d.ellipse([c - r + 5, c - r + 5, c + r - 5, c + r - 5], fill=(20, 26, 38, 255))
    # кристалл: верх — корона, низ — павильон
    top, girdle, bot = c - 210, c - 50, c + 230
    W, w = 230, 120
    crown = [(c - w, top), (c + w, top), (c + W, girdle), (c - W, girdle)]
    facets = [
        ([(c - w, top), (c - 40, top), (c - 90, girdle), (c - W, girdle)], (120, 190, 250)),
        ([(c - 40, top), (c + 40, top), (c + 90, girdle), (c - 90, girdle)], (185, 228, 255)),
        ([(c + 40, top), (c + w, top), (c + W, girdle), (c + 90, girdle)], (80, 150, 225)),
        ([(c - W, girdle), (c - 90, girdle), (c, bot)], (60, 125, 210)),
        ([(c - 90, girdle), (c + 90, girdle), (c, bot)], (110, 180, 245)),
        ([(c + 90, girdle), (c + W, girdle), (c, bot)], (40, 95, 180)),
    ]
    for poly, col in facets:
        d.polygon(poly, fill=col + (255,))
    edge = (225, 245, 255, 255)
    for poly, _ in facets:
        d.line(poly + [poly[0]], fill=edge, width=7, joint="curve")
    # блик
    spark = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    sd = ImageDraw.Draw(spark)
    sx, sy = c - 70, top + 60
    sd.polygon([(sx, sy - 70), (sx + 14, sy - 14), (sx + 70, sy), (sx + 14, sy + 14), (sx, sy + 70), (sx - 14, sy + 14),
                (sx - 70, sy), (sx - 14, sy - 14)], fill=(255, 255, 255, 235))
    img = Image.alpha_composite(img, spark.filter(ImageFilter.GaussianBlur(2)))
    if not simple:
      pass
    # зелёная стрелка «растёт» в правом нижнем углу
    ar = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ad = ImageDraw.Draw(ar)
    ad.ellipse([N - 360, N - 360, N - 70, N - 70], fill=(22, 28, 38, 255), outline=(123, 216, 143, 255), width=18)
    ax, ay = N - 215, N - 215
    ad.polygon([(ax, ay - 95), (ax + 85, ay + 5), (ax + 30, ay + 5), (ax + 30, ay + 90), (ax - 30, ay + 90),
                (ax - 30, ay + 5), (ax - 85, ay + 5)], fill=(123, 216, 143, 255))
    img = img if simple else Image.alpha_composite(img, ar)
    return img

img, small = draw(False), draw(True)
img.resize((256, 256), Image.LANCZOS).save(sys.argv[1] + "/icon.png")
frames = [(img if s >= 48 else small).resize((s, s), Image.LANCZOS) for s in (256, 128, 64, 48, 32, 24, 16)]
frames[0].save(sys.argv[1] + "/icon.ico", format="ICO", sizes=[f.size for f in frames], append_images=frames[1:])
