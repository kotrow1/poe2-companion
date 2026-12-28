"""Иконка PoE2 Companion: своя сфера хаоса (золотой шар с тёмным вихрем — нарисовано с нуля, не ассет игры)
и лента «COMPANION». До 64 px — только сфера (надпись не читается). Запуск: python tools/make_icon.py data"""
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

N = 1024
yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
FONTS = ["/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf", "C:/Windows/Fonts/timesbd.ttf"]


def font(size):
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def rgba(a):
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")


def background(pad=20, radius=200):
    rs = np.random.RandomState(7)
    noise = np.array(Image.fromarray((rs.rand(N // 8, N // 8) * 255).astype(np.uint8)).resize((N, N), Image.BICUBIC),
                     np.float32) / 255
    v = 1 - np.clip(np.hypot(xx - N / 2, yy - N * 0.45) / (N * 0.7), 0, 1) ** 1.5
    base = 12 + 26 * v + 9 * noise + 4 * rs.rand(N, N)
    a = np.stack([base * 1.08, base * 0.95, base * 0.8, np.full_like(base, 255)], -1)
    m = Image.new("L", (N, N), 0)
    ImageDraw.Draw(m).rounded_rectangle([pad, pad, N - pad, N - pad], radius=radius, fill=255)
    out = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    out.paste(rgba(a), (0, 0), m)
    return out, m


def frame(img, pad=20, radius=200, width=36):
    d = ImageDraw.Draw(img)
    cols = [(64, 40, 14), (140, 96, 36), (210, 166, 88), (248, 218, 146), (190, 140, 62), (90, 58, 20)]
    for i, col in enumerate(cols):
        o = pad + i * width // len(cols)
        d.rounded_rectangle([o, o, N - o, N - o], radius=radius - i * width // len(cols), outline=col + (255,),
                            width=width // len(cols) + 1)
    return img


def chaos_orb(cx, cy, r):
    """Золотой шар с закрученным тёмным вихрем внутри (своя трактовка сферы хаоса)."""
    dx, dy = (xx - cx) / r, (yy - cy) / r
    d = np.hypot(dx, dy)
    th = np.arctan2(dy, dx)
    inside = d <= 1
    # свечение
    glow = np.clip(1 - (d - 1) / 0.5, 0, 1) ** 2 * (d > 1)
    out = np.zeros((N, N, 4), np.float32)
    out[..., 0], out[..., 1], out[..., 2], out[..., 3] = 255, 170, 60, glow * 140
    # золото: свет сверху-слева, тень к краю
    light = np.clip(1 - np.hypot(dx + 0.35, dy + 0.4) / 1.55, 0, 1) ** 1.1
    gold = np.stack([110 + 145 * light, 62 + 150 * light, 14 + 110 * light ** 1.5], -1)
    # вихрь: спиральные рукава к центру, темнее в середине
    arms = 0.5 + 0.5 * np.sin(3 * th + 7.5 * np.log(d + 0.06))
    depth = np.clip(1 - d / 0.78, 0, 1)
    dark = np.clip(arms ** 2.2 * (0.25 + 0.95 * depth) + depth ** 2.5 * 0.9, 0, 1)
    vortex = gold * (1 - 0.88 * dark[..., None]) + np.array([40, 10, 0]) * dark[..., None] * 0.2
    # светлые гребни между рукавами
    ridge = np.clip((arms - 0.85) / 0.15, 0, 1) * (1 - depth) * (d < 0.95)
    vortex = vortex * (1 - ridge[..., None]) + np.array([255, 236, 170]) * ridge[..., None]
    edge = np.clip((d - 0.8) / 0.2, 0, 1)
    vortex = vortex * (1 - 0.5 * edge[..., None])
    for i in range(3):
        out[..., i] = np.where(inside, vortex[..., i], out[..., i])
    out[..., 3] = np.where(inside, 255, out[..., 3])
    img = rgba(out)
    # ободок и блик
    d2 = ImageDraw.Draw(img)
    d2.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(80, 46, 10, 255), width=int(r * 0.04))
    hl = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ImageDraw.Draw(hl).ellipse([cx - r * 0.62, cy - r * 0.78, cx - r * 0.08, cy - r * 0.42], fill=(255, 255, 240, 150))
    return Image.alpha_composite(img, hl.filter(ImageFilter.GaussianBlur(r * 0.08)))


def ribbon(img, text, cy, h=150):
    """Золотая лента с надписью — «компаньон»."""
    x0, x1 = 70, N - 70
    rib = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(rib)
    for sx, xe in ((x0 - 10, x0 + 90), (x1 + 10, x1 - 90)):          # хвосты ленты
        d.polygon([(sx, cy - h * 0.25), (xe, cy - h * 0.25), (xe, cy + h * 0.65), (sx, cy + h * 0.65),
                   (sx + (40 if sx < N / 2 else -40), cy + h * 0.2)], fill=(120, 80, 26, 255))
    d.rounded_rectangle([x0 + 40, cy - h / 2, x1 - 40, cy + h / 2], radius=18, fill=(70, 44, 14, 255))
    g = np.zeros((N, N, 4), np.float32)
    t = np.clip((yy - (cy - h / 2)) / h, 0, 1)
    shade = 1 - 0.45 * np.abs(t - 0.35) * 2
    g[..., 0], g[..., 1], g[..., 2] = 240 * shade, 196 * shade, 110 * shade
    g[..., 3] = 255
    m = Image.new("L", (N, N), 0)
    ImageDraw.Draw(m).rounded_rectangle([x0 + 52, cy - h / 2 + 12, x1 - 52, cy + h / 2 - 12], radius=12, fill=255)
    rib.paste(rgba(g), (0, 0), m)
    sh = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x0 + 50, cy - h / 2 + 20, x1 - 30, cy + h / 2 + 24], radius=20, fill=(0, 0, 0, 170))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(14)))
    img = Image.alpha_composite(img, rib)
    f = font(int(h * 0.62))
    dd = ImageDraw.Draw(img)
    bb = dd.textbbox((0, 0), text, font=f)
    dd.text((N / 2 - (bb[0] + bb[2]) / 2, cy - (bb[1] + bb[3]) / 2), text, font=f, fill=(52, 30, 8, 255))
    return img


def draw(simple):
    img, m = background()
    if simple:
        img = Image.alpha_composite(img, chaos_orb(N / 2, N / 2, 380))
    else:
        img = Image.alpha_composite(img, chaos_orb(N / 2, N * 0.41, 300))
        img = ribbon(img, "COMPANION", N * 0.81)
    a = np.array(img)
    a[..., 3] = np.minimum(a[..., 3], np.array(m))
    return frame(Image.fromarray(a))


if __name__ == "__main__":
    out = sys.argv[1]
    img, small = draw(False), draw(True)
    img.resize((256, 256), Image.LANCZOS).save(out + "/icon.png")
    frames = [(img if s >= 128 else small).resize((s, s), Image.LANCZOS) for s in (256, 128, 64, 48, 32, 24, 16)]
    frames[0].save(out + "/icon.ico", format="ICO", sizes=[f.size for f in frames], append_images=frames[1:])
    if len(sys.argv) > 2:
        prev = Image.new("RGBA", (720, 320), (36, 38, 44, 255))
        big = img.resize((300, 300), Image.LANCZOS)
        prev.paste(big, (10, 10), big)
        x = 330
        for f in frames[1:]:
            prev.paste(f, (x, 300 - f.size[1]), f)
            x += f.size[0] + 14
        prev.save(sys.argv[2])
