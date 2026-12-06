"""Procedural high-detail 2D textures uploaded to OpenGL with mipmaps."""

from __future__ import annotations
import math
import os
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
from OpenGL.GL import (
    GL_LINEAR,
    GL_LINEAR_MIPMAP_LINEAR,
    GL_REPEAT,
    GL_RGBA,
    GL_CLAMP_TO_EDGE,
    GL_TEXTURE_2D,
    GL_TEXTURE_MAG_FILTER,
    GL_TEXTURE_MIN_FILTER,
    GL_TEXTURE_WRAP_S,
    GL_TEXTURE_WRAP_T,
    GL_UNSIGNED_BYTE,
    glBindTexture,
    glGenTextures,
    glGenerateMipmap,
    glTexImage2D,
    glTexParameteri,
)


def upload_pil_texture(img: Image.Image, clamp: bool = False) -> int:
    rgba = img.convert("RGBA").transpose(Image.FLIP_TOP_BOTTOM)
    data = rgba.tobytes()
    tex_id = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, tex_id)
    wrap = GL_CLAMP_TO_EDGE if clamp else GL_REPEAT
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, wrap)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, wrap)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    glTexImage2D(
        GL_TEXTURE_2D, 0, GL_RGBA, rgba.width, rgba.height, 0, GL_RGBA, GL_UNSIGNED_BYTE, data
    )
    glGenerateMipmap(GL_TEXTURE_2D)
    glBindTexture(GL_TEXTURE_2D, 0)
    return int(tex_id)


_upload_pil = upload_pil_texture


def _load_downloaded_or_fallback(
    filename: str,
    fallback_fn,
    clamp: bool = False,
    tint: tuple[float, float, float] | None = None,
) -> int:
    assets_tex = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "assets",
        "textures",
        filename,
    )
    if os.path.exists(assets_tex):
        img = Image.open(assets_tex).convert("RGB")
        if tint is not None:
            arr = np.array(img, dtype=np.float32)
            arr[..., 0] *= tint[0]
            arr[..., 1] *= tint[1]
            arr[..., 2] *= tint[2]
            img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
        return upload_pil_texture(img, clamp=clamp)
    return upload_pil_texture(fallback_fn(), clamp=clamp)


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["consolab.ttf", "arialbd.ttf", "segoeuib.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "consola.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _make_wood(
    w: int,
    h: int,
    c_dark: tuple[int, int, int],
    c_light: tuple[int, int, int],
    ring_scale: float = 14.0,
    seed: int = 1,
) -> Image.Image:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = x / w
    ny = y / h
    # Smooth multi-octave wood fibers running horizontally along X
    wave = (
        np.sin(ny * ring_scale * math.pi + 1.8 * np.sin(nx * 2.0 * math.pi + ny * 5.0))
        * 0.5
        + 0.5
    )
    fine = (
        np.sin(ny * 95.0 + 0.8 * np.sin(nx * 8.0 * math.pi)) * 0.16
        + rng.normal(0.0, 0.04, size=(h, w))
    )
    t = np.clip(wave * 0.78 + fine + 0.12, 0.0, 1.0)[..., None]
    col = np.array(c_dark, dtype=np.float32) * (1.0 - t) + np.array(c_light, dtype=np.float32) * t
    arr = np.clip(col, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


def _make_wallpaper(with_marks: bool = False) -> Image.Image:
    w, h = 512, 512
    rng = np.random.default_rng(7)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    base = np.full((h, w, 3), [216, 214, 208], dtype=np.float32)
    # Subtle vertical embossed stripes & paper seam
    stripes = np.sin(x * 0.55) * 3.2 + rng.normal(0.0, 2.6, size=(h, w))
    grad = -10.0 * (y / h)  # very slight warm vignette toward floor
    base += (stripes + grad)[..., None]
    arr = np.clip(base, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)
    # Faint wallpaper strip seams
    for sx in (128, 256, 384):
        draw.line([(sx, 0), (sx, h)], fill=(203, 201, 195), width=1)
    if with_marks:
        # Tiny pale yellow/beige tape remnants on left wall area (as in Photo 1)
        marks = [(92, 230), (118, 218), (105, 255), (134, 248), (85, 276), (122, 282), (144, 266)]
        for mx, my in marks:
            draw.rectangle([mx, my, mx + 7, my + 6], fill=(224, 214, 184), outline=(196, 190, 172))
    return img


def _make_floor_linoleum() -> Image.Image:
    w, h = 512, 512
    img = _make_wood(w, h, (56, 40, 26), (92, 68, 44), ring_scale=22.0, seed=12)
    draw = ImageDraw.Draw(img)
    # Geometric diamond / parquet tile lines visible in bottom-right of Photo 1
    step = 128
    for gx in range(-w, w * 2, step):
        draw.line([(gx, 0), (gx + h, h)], fill=(128, 108, 82), width=3)
        draw.line([(gx, h), (gx + h, 0)], fill=(118, 98, 72), width=2)
    for gx in range(0, w, step):
        draw.rectangle([gx + 4, 4, gx + step - 4, h - 4], outline=(70, 52, 34), width=1)
    return img.filter(ImageFilter.SMOOTH_MORE)


def _make_carpet() -> Image.Image:
    w, h = 256, 256
    rng = np.random.default_rng(19)
    base = np.full((h, w, 3), [128, 110, 94], dtype=np.float32)
    weave = rng.normal(0.0, 9.5, size=(h, w, 3))
    arr = np.clip(base + weave, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB").filter(ImageFilter.SMOOTH)


def _make_blue_curtain() -> Image.Image:
    """Blue-lavender damask patterned curtain matching Photos 1 & 2."""
    w, h = 512, 512
    rng = np.random.default_rng(31)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    # Woven fabric base in dusty periwinkle-violet
    base = np.empty((h, w, 3), dtype=np.float32)
    base[..., 0] = 128 + rng.normal(0, 3.5, (h, w))
    base[..., 1] = 136 + rng.normal(0, 3.5, (h, w))
    base[..., 2] = 178 + rng.normal(0, 3.5, (h, w))

    # Damask botanical scroll motif using symmetric trig harmonics
    ux = x / w * 4.0 * math.pi * 2.0
    uy = y / h * 4.0 * math.pi * 2.0
    damask = (
        np.cos(ux) * np.cos(uy)
        + 0.55 * np.cos(2.0 * ux) * np.sin(uy * 1.5)
        + 0.45 * np.sin(ux * 3.0 + np.cos(uy * 2.0))
    )
    highlight = (damask > 0.42).astype(np.float32) * 24.0 + np.clip(damask * 9.0, -10.0, 16.0)
    base[..., 0] += highlight * 0.95
    base[..., 1] += highlight * 0.95
    base[..., 2] += highlight * 1.05
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), mode="RGB")


def _make_lace_curtain() -> Image.Image:
    """Warm beige crochet floral curtain from Photo 2."""
    w, h = 512, 512
    img = Image.new("RGB", (w, h), (186, 174, 152))
    draw = ImageDraw.Draw(img)
    # Openwork mesh grid
    for gx in range(0, w, 8):
        draw.line([(gx, 0), (gx, h)], fill=(166, 153, 132), width=1)
    for gy in range(0, h, 8):
        draw.line([(0, gy), (w, gy)], fill=(166, 153, 132), width=1)

    # Large cream 8-petal flowers matching Photo 2 (kept clear of top/bottom wrap seams)
    centers = [
        (110, 96), (345, 135), (145, 245), (375, 285), (120, 395), (350, 415),
        (248, 175), (255, 340),
    ]
    for cx, cy in centers:
        for p in range(8):
            ang = p * math.pi / 4.0
            px = cx + math.cos(ang) * 32
            py = cy + math.sin(ang) * 32
            draw.ellipse([px - 16, py - 16, px + 16, py + 16], fill=(224, 215, 196), outline=(152, 138, 118))
        draw.ellipse([cx - 15, cy - 15, cx + 15, cy + 15], fill=(162, 146, 122), outline=(222, 212, 194), width=3)
    draw.rectangle([0, h - 14, w, h], fill=(196, 184, 162))
    return img.filter(ImageFilter.SMOOTH)


def _make_blinds() -> Image.Image:
    """Horizontal white Venetian blinds texture (Photo 2 left window sash)."""
    w, h = 256, 512
    img = Image.new("RGB", (w, h), (232, 236, 242))
    draw = ImageDraw.Draw(img)
    slat_h = 12
    for y in range(0, h, slat_h):
        draw.rectangle([0, y, w, y + 4], fill=(246, 248, 252))
        draw.rectangle([0, y + 5, w, y + 9], fill=(214, 220, 228))
        draw.line([(0, y + slat_h - 1), (w, y + slat_h - 1)], fill=(168, 176, 188), width=1)
    # Two vertical ladder strings
    for sx in (36, w - 36):
        draw.line([(sx, 0), (sx, h)], fill=(205, 210, 218), width=2)
    return img


def _make_screen_sunset() -> Image.Image:
    """Sci-fi golden-orange sunset cityscape wallpaper on left monitor & laptop (Photo 1)."""
    w, h = 640, 360
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    ny = y / h
    nx = x / w

    # Sky gradient: warm dusty rose/gold top -> glowing peach horizon
    r = 248 - 35 * (1.0 - ny) ** 1.4
    g = 195 - 55 * (1.0 - ny) ** 1.6 + 28 * np.exp(-((nx - 0.44) ** 2 + (ny - 0.56) ** 2) / 0.08)
    b = 165 - 40 * ny + 25 * (1.0 - ny)
    arr = np.stack([r, g, b], axis=-1)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img)

    # Giant bright golden sun disc
    sun_cx, sun_cy, sun_r = int(w * 0.43), int(h * 0.58), 96
    for rad in range(sun_r + 36, sun_r, -4):
        alpha_c = (255, 222, 168)
        draw.ellipse([sun_cx - rad, sun_cy - rad, sun_cx + rad, sun_cy + rad], outline=alpha_c)
    draw.ellipse(
        [sun_cx - sun_r, sun_cy - sun_r, sun_cx + sun_r, sun_cy + sun_r],
        fill=(255, 238, 186),
    )

    # Distant misty city towers + tall dramatic crimson-violet spire on the right (exact Photo 1!)
    rng = np.random.default_rng(101)
    for bx in range(0, w, 18):
        bh = int(rng.integers(32, 95))
        dist_tint = (198, 138, 128) if bx > 140 and bx < 490 else (168, 108, 112)
        draw.rectangle([bx, h - 22 - bh, bx + 15, h - 22], fill=dist_tint)

    # Tall right-side sci-fi citadel tower
    draw.polygon([(525, h - 22), (542, 78), (556, 78), (572, h - 22)], fill=(208, 96, 102))
    draw.rectangle([505, 168, 528, h - 22], fill=(182, 92, 104))
    draw.rectangle([566, 145, 588, h - 22], fill=(165, 86, 98))

    # Foreground dark maroon-purple industrial silhouette on bottom-left
    draw.rectangle([0, h - 68, 155, h - 22], fill=(92, 46, 66))
    draw.rectangle([28, h - 98, 68, h - 68], fill=(108, 56, 76))

    # Dark Windows taskbar along bottom
    draw.rectangle([0, h - 22, w, h], fill=(24, 24, 32))
    for ix, ic in enumerate([(70, 165, 255), (245, 190, 70), (95, 215, 130), (235, 95, 95), (190, 130, 250)]):
        px = w // 2 - 55 + ix * 22
        draw.rectangle([px, h - 17, px + 13, h - 5], fill=ic)
    return img


def _make_screen_center() -> Image.Image:
    """Main center monitor dark browser dashboard ('18:11:22 / Good evening, John', Photo 1)."""
    w, h = 800, 450
    img = Image.new("RGB", (w, h), (26, 23, 28))
    draw = ImageDraw.Draw(img)

    # Subtle warm radial ambient glow in center of dark wallpaper
    for rad in range(260, 10, -8):
        v = int(26 + (260 - rad) * 0.06)
        draw.ellipse([w // 2 - rad * 1.4, h // 2 - rad, w // 2 + rad * 1.4, h // 2 + rad], fill=(v + 6, v, v + 4))

    # Browser top chrome & tab bar
    draw.rectangle([0, 0, w, 34], fill=(18, 18, 22))
    draw.rectangle([8, 6, 165, 32], fill=(36, 36, 44))
    draw.rectangle([0, 34, w, 56], fill=(32, 32, 38))
    # URL pill
    draw.rounded_rectangle([110, 38, w - 90, 52], radius=6, fill=(22, 22, 27))

    f_clock = _load_font(38, bold=True)
    f_greet = _load_font(20, bold=True)
    f_small = _load_font(12, bold=False)

    draw.text((w // 2 - 76, 108), "18:11:22", fill=(244, 242, 246), font=f_clock)
    draw.text((w // 2 - 48, 152), "Tuesday, December 1", fill=(168, 164, 174), font=f_small)
    draw.text((w // 2 - 88, 194), "Good evening, John", fill=(238, 235, 242), font=f_greet)

    # Search bar
    draw.rounded_rectangle([w // 2 - 145, 232, w // 2 + 145, 258], radius=12, fill=(44, 41, 49), outline=(74, 70, 82))

    # Row of white/pastel app shortcut icons (exact layout on center monitor!)
    icon_colors = [
        (235, 85, 75), (245, 245, 250), (88, 101, 242), (240, 240, 245),
        (55, 185, 120), (245, 165, 50), (90, 170, 250), (235, 235, 242), (185, 110, 240),
    ]
    start_x = w // 2 - (len(icon_colors) * 34) // 2
    for i, col in enumerate(icon_colors):
        ix = start_x + i * 34
        draw.rounded_rectangle([ix, 286, ix + 24, 310], radius=6, fill=col)

    # Bottom Windows 11 Taskbar
    draw.rectangle([0, h - 28, w, h], fill=(16, 18, 24))
    tb_cols = [
        (65, 165, 255), (220, 225, 235), (245, 195, 65), (75, 205, 115),
        (235, 85, 75), (95, 145, 245), (165, 105, 245), (80, 200, 220),
    ]
    tx0 = w // 2 - (len(tb_cols) * 26) // 2
    for i, col in enumerate(tb_cols):
        tx = tx0 + i * 26
        draw.rounded_rectangle([tx, h - 22, tx + 17, h - 6], radius=4, fill=col)
    return img


def _make_keyboard_tex() -> Image.Image:
    w, h = 512, 192
    img = Image.new("RGB", (w, h), (26, 27, 31))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([4, 4, w - 5, h - 5], radius=8, fill=(32, 34, 39), outline=(52, 55, 62), width=2)
    rows = 6
    cols = 18
    pad_x, pad_y = 14, 14
    kw = (w - 2 * pad_x) / cols
    kh = (h - 2 * pad_y) / rows
    for r in range(rows):
        c = 0
        while c < cols:
            span = 5 if (r == 5 and c == 4) else (2 if (c == 0 and r in (2, 3, 4)) or (c == 13 and r == 2) else 1)
            if c + span > cols:
                span = cols - c
            x0 = int(pad_x + c * kw + 2)
            y0 = int(pad_y + r * kh + 2)
            x1 = int(pad_x + (c + span) * kw - 2)
            y1 = int(pad_y + (r + 1) * kh - 2)
            draw.rounded_rectangle([x0, y0, x1, y1], radius=3, fill=(43, 45, 52), outline=(88, 94, 106), width=1)
            # Tiny key legend dot/bar
            draw.line([(x0 + 5, y0 + 6), (min(x1 - 4, x0 + 11), y0 + 6)], fill=(195, 202, 214), width=1)
            c += span
    return img


def _make_laptop_deck() -> Image.Image:
    """Lenovo LOQ/Legion style metallic grey palmrest + dark keyboard + touchpad + RTX sticker."""
    w, h = 512, 384
    img = Image.new("RGB", (w, h), (118, 122, 129))
    draw = ImageDraw.Draw(img)
    # Recessed dark keyboard well in upper 62%
    draw.rounded_rectangle([24, 22, w - 24, 232], radius=8, fill=(30, 32, 37))
    kb = _make_keyboard_tex().resize((w - 56, 200), Image.Resampling.LANCZOS)
    img.paste(kb, (28, 27))
    # Touchpad on palmrest
    draw.rounded_rectangle([156, 250, 322, 362], radius=6, fill=(104, 108, 115), outline=(86, 90, 96), width=2)
    # Power button LED at top center
    draw.ellipse([w // 2 - 5, 8, w // 2 + 5, 18], fill=(210, 235, 255))
    # NVIDIA GeForce RTX green sticker & Intel sticker on bottom-right palmrest (exact Photo 1!)
    draw.rectangle([432, 322, 466, 350], fill=(118, 185, 0), outline=(230, 245, 210))
    draw.rectangle([436, 292, 462, 316], fill=(225, 232, 240), outline=(90, 110, 140))
    return img


def _make_chair_leather() -> Image.Image:
    """Black grained faux-leather with white wear scuffs near top edge (Photo 1 chair)."""
    w, h = 512, 512
    rng = np.random.default_rng(55)
    base = np.full((h, w, 3), 26.0, dtype=np.float32)
    grain = rng.normal(0.0, 5.5, size=(h, w, 1))
    img = Image.fromarray(np.clip(base + grain, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img)
    # Characteristic white faux-leather peeling speckles near top crest (y < 140)
    for _ in range(85):
        sx = int(rng.integers(35, w - 35))
        sy = int(rng.integers(14, 150))
        rw = int(rng.integers(2, 9))
        rh = int(rng.integers(2, 6))
        draw.ellipse([sx, sy, sx + rw, sy + rh], fill=(212, 216, 222))
    return img


def _make_clock_face() -> Image.Image:
    """Wooden LED digital clock displaying '18:11 19°' in glowing warm orange (Photos 1 & 2)."""
    w, h = 512, 192
    img = _make_wood(w, h, (186, 146, 102), (218, 180, 134), ring_scale=8.0, seed=77)
    draw = ImageDraw.Draw(img)
    f_big = _load_font(86, bold=True)
    f_sm = _load_font(52, bold=True)
    # Soft orange LED glow halo
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.text((42, 46), "18:11", fill=(255, 140, 25, 220), font=f_big)
    gdraw.text((334, 66), "19°", fill=(255, 140, 25, 210), font=f_sm)
    glow = glow.filter(ImageFilter.GaussianBlur(radius=7))
    img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")
    draw = ImageDraw.Draw(img)
    draw.text((42, 46), "18:11", fill=(255, 228, 150), font=f_big)
    draw.text((334, 66), "19°", fill=(255, 222, 140), font=f_sm)
    return img


def _make_power_station_front() -> Image.Image:
    """Portable power station front panel (charcoal body, LCD screen, AC sockets)."""
    w, h = 256, 256
    img = Image.new("RGB", (w, h), (68, 74, 78))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([12, 12, w - 12, h - 12], radius=14, fill=(54, 60, 64), outline=(92, 98, 104), width=3)
    # Glowing cyan/green status LCD screen
    draw.rounded_rectangle([32, 30, 150, 92], radius=6, fill=(14, 24, 28), outline=(145, 215, 45), width=2)
    f_lcd = _load_font(28, bold=True)
    draw.text((48, 44), "98%", fill=(130, 245, 190), font=f_lcd)
    # USB ports
    for ux in (172, 202):
        draw.rectangle([ux, 40, ux + 18, 52], fill=(22, 26, 30), outline=(145, 215, 45))
        draw.rectangle([ux, 66, ux + 18, 76], fill=(35, 115, 215))
    # Two AC 220V sockets below
    for sx in (72, 176):
        draw.ellipse([sx - 34, 128, sx + 34, 196], fill=(38, 42, 46), outline=(112, 118, 124), width=2)
        draw.ellipse([sx - 14, 156, sx - 6, 164], fill=(14, 16, 18))
        draw.ellipse([sx + 6, 156, sx + 14, 164], fill=(14, 16, 18))
    return img


def _make_bamboo_stripes() -> Image.Image:
    """Striped wooden desk organizer texture (top of wall shelf in Photo 1)."""
    w, h = 256, 256
    img = Image.new("RGB", (w, h), (150, 112, 74))
    draw = ImageDraw.Draw(img)
    palette = [(178, 138, 94), (124, 86, 52), (204, 168, 122), (102, 68, 40), (162, 120, 78)]
    # Vertical slats in upper half, horizontal bands in lower half (exact match to Photo 1!)
    for x in range(0, w, 12):
        col = palette[(x // 12) % len(palette)]
        draw.rectangle([x, 0, x + 11, h // 2], fill=col, outline=(86, 56, 34))
    for y in range(h // 2, h, 10):
        col = palette[(y // 10) % len(palette)]
        draw.rectangle([0, y, w, y + 9], fill=col, outline=(86, 56, 34))
    return img


def _make_wicker_white() -> Image.Image:
    """White openwork diamond wicker bowl texture (inside wall shelf in Photo 1)."""
    w, h = 256, 256
    img = Image.new("RGB", (w, h), (48, 42, 40))
    draw = ImageDraw.Draw(img)
    step = 24
    for i in range(-w, w * 2, step):
        draw.line([(i, 0), (i + h, h)], fill=(236, 234, 226), width=6)
        draw.line([(i, h), (i + h, 0)], fill=(224, 222, 212), width=6)
    draw.rectangle([0, 0, w, 26], fill=(242, 240, 232))
    draw.rectangle([0, h - 28, w, h], fill=(236, 234, 226))
    return img


def _make_book_spines() -> Image.Image:
    w, h = 256, 256
    img = Image.new("RGB", (w, h), (32, 54, 44))
    draw = ImageDraw.Draw(img)
    bands = [
        (0, 64, (28, 62, 48), (225, 232, 224)),
        (64, 128, (228, 232, 236), (38, 72, 58)),
        (128, 192, (34, 48, 68), (235, 215, 165)),
        (192, 256, (42, 76, 58), (236, 238, 232)),
    ]
    for y0, y1, bg, accent in bands:
        draw.rectangle([0, y0, w, y1 - 2], fill=bg)
        draw.rectangle([28, y0 + 10, 118, y1 - 12], fill=accent)
        draw.rectangle([160, y0 + 14, 228, y1 - 14], fill=accent)
    return img


def _make_kombucha_can() -> Image.Image:
    w, h = 256, 256
    img = Image.new("RGB", (w, h), (235, 238, 242))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, w, 18], fill=(192, 198, 206))
    draw.rectangle([0, h - 16, w, h], fill=(192, 198, 206))
    f_b = _load_font(28, bold=True)
    draw.text((28, 68), "SOLID", fill=(36, 40, 46), font=f_b)
    draw.text((28, 102), "KOMBUCHA", fill=(36, 40, 46), font=f_b)
    draw.rectangle([28, 148, 196, 166], fill=(82, 152, 122))
    return img


def _make_snow_fresh() -> Image.Image:
    w, h = 512, 512
    rng = np.random.default_rng(202)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    drifts = (
        np.sin(x * 0.035) * np.cos(y * 0.035) * 10.0
        + np.sin(x * 0.11 + y * 0.09) * 5.0
        + rng.normal(0.0, 4.5, size=(h, w))
    )
    sparkles = (rng.random((h, w)) > 0.992).astype(np.float32) * 25.0
    r = 226 + drifts + sparkles
    g = 235 + drifts + sparkles
    b = 248 + drifts * 0.7 + sparkles
    return Image.fromarray(np.clip(np.stack([r, g, b], axis=-1), 0, 255).astype(np.uint8), mode="RGB")


def _make_ice_path() -> Image.Image:
    """Packed snowy cobblestone footpath for outdoor multi-texturing."""
    w, h = 512, 512
    rng = np.random.default_rng(209)
    img = Image.new("RGB", (w, h), (142, 156, 178))
    draw = ImageDraw.Draw(img)
    # Stone pavers peeking through packed snow & blue ice sheen
    for row_i, y in enumerate(range(0, h, 48)):
        offset = 32 if (row_i % 2) else 0
        for x in range(-32, w, 64):
            shade = int(rng.integers(-16, 18))
            col = (118 + shade, 130 + shade, 152 + shade)
            draw.rounded_rectangle(
                [x + offset + 4, y + 4, x + offset + 58, y + 42],
                radius=8,
                fill=col,
                outline=(198, 212, 232),
                width=3,
            )
    arr = np.array(img, dtype=np.float32) + rng.normal(0.0, 6.0, size=(h, w, 3))
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")


def _make_glass_tint() -> Image.Image:
    w, h = 256, 256
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    diag = np.exp(-(((x + y - 240.0) / 55.0) ** 2)) * 45.0
    r = 165 + diag
    g = 198 + diag
    b = 232 + diag * 0.8
    return Image.fromarray(np.clip(np.stack([r, g, b], axis=-1), 0, 255).astype(np.uint8), mode="RGB")


def _make_frost_pattern() -> Image.Image:
    """Crystalline ice/frost grayscale-RGB mask for window multi-texturing."""
    w, h = 256, 256
    rng = np.random.default_rng(303)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    cryst = (
        np.abs(np.sin(x * 0.19 + np.cos(y * 0.23) * 2.5))
        * np.abs(np.cos(y * 0.21 + np.sin(x * 0.17) * 2.5))
    )
    val = np.clip(cryst * 220.0 + rng.normal(0, 18, (h, w)), 30, 255).astype(np.uint8)
    return Image.fromarray(np.stack([val, val, val], axis=-1), mode="RGB")


def _make_pine_snow() -> Image.Image:
    """Evergreen pine boughs with lush needles and fluffy winter snow fringes."""
    w, h = 512, 512
    rng = np.random.default_rng(404)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    ny = y / h  # Note: after FLIP_TOP_BOTTOM, ny near 1.0 is bottom rim (v=0), ny near 0.0 is cone apex (v=1)
    nx = x / w * 2.0 * math.pi
    # Fluffy scalloped snow resting along the outer/lower fringe of each pine cone + snow patches
    fringe_snow = ny > (0.70 + 0.10 * np.sin(nx * 7.0) + 0.06 * np.cos(nx * 13.0))
    crown_snow = ny < (0.22 + 0.08 * np.sin(nx * 5.0))
    patch_snow = (
        np.sin(nx * 6.0 + ny * 14.0) * np.cos(nx * 9.0 - ny * 11.0) > 0.62
    )
    is_snow = fringe_snow | crown_snow | patch_snow

    needle_tex = np.sin(x * 0.65 + np.sin(y * 0.35) * 2.0) * 8.0 + rng.normal(0, 5, (h, w))
    pine = np.empty((h, w, 3), dtype=np.float32)
    pine[..., 0] = 24 + needle_tex * 0.5
    pine[..., 1] = 66 + needle_tex
    pine[..., 2] = 44 + needle_tex * 0.7

    snow = np.empty((h, w, 3), dtype=np.float32)
    snow[..., 0] = 228 + rng.normal(0, 4, (h, w))
    snow[..., 1] = 236 + rng.normal(0, 4, (h, w))
    snow[..., 2] = 248 + rng.normal(0, 3, (h, w))

    out = np.where(is_snow[..., None], snow, pine)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), mode="RGB").filter(ImageFilter.SMOOTH)


def _make_winter_sky() -> Image.Image:
    """Panoramic winter twilight sky with stars, soft clouds & pale moon glow."""
    w, h = 1024, 512
    rng = np.random.default_rng(505)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    ny = y / h  # 0 = top zenith, 1 = horizon

    r = 16 + 52 * (ny ** 1.7)
    g = 26 + 72 * (ny ** 1.55)
    b = 54 + 98 * (ny ** 1.35)
    clouds = 14.0 * np.sin(x * 0.018 + np.cos(y * 0.025) * 2.0) * (ny ** 0.8)
    arr = np.stack([r + clouds * 0.7, g + clouds * 0.85, b + clouds], axis=-1)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img)

    # Stars in upper sky
    for _ in range(220):
        sx = int(rng.integers(0, w))
        sy = int(rng.integers(0, int(h * 0.62)))
        br = int(rng.integers(150, 255))
        draw.point((sx, sy), fill=(br, br, min(255, br + 20)))

    # Soft winter moon in upper sky
    mcx, mcy = int(w * 0.56), int(h * 0.26)
    for mr in range(56, 18, -4):
        v = int(85 + (56 - mr) * 3)
        draw.ellipse([mcx - mr, mcy - mr, mcx + mr, mcy + mr], fill=(v, v + 12, min(255, v + 32)))
    draw.ellipse([mcx - 18, mcy - 18, mcx + 18, mcy + 18], fill=(238, 244, 255))
    return img


def _make_hallway_painting() -> Image.Image:
    """Framed winter mountain artwork hanging in the hallway beyond the left doorway."""
    w, h = 512, 384
    img = Image.new("RGB", (w, h), (34, 48, 76))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        c = (
            int(40 + 135 * (y / h)),
            int(58 + 115 * (y / h)),
            int(104 + 92 * (y / h)),
        )
        draw.line([(0, y), (w, y)], fill=c)
    draw.ellipse([330, 52, 410, 132], fill=(252, 232, 186))
    # Snowy mountain peaks
    draw.polygon([(20, h), (165, 128), (310, h)], fill=(72, 92, 126))
    draw.polygon([(125, 190), (165, 128), (206, 192), (178, 178), (152, 194)], fill=(238, 244, 252))
    draw.polygon([(195, h), (355, 108), (505, h)], fill=(54, 72, 104))
    draw.polygon([(310, 180), (355, 108), (402, 182), (372, 166), (338, 184)], fill=(242, 246, 255))
    draw.rectangle([0, h - 56, w, h], fill=(224, 234, 246))
    return img


def build_all_textures() -> dict[str, int]:
    """Load downloaded CC0 PBR textures and generate custom room/UI 2D textures."""
    return {
        # Real downloaded CC0 textures from Poly Haven (with graceful procedural fallback)
        "desk_wood": _load_downloaded_or_fallback(
            "rosewood_veneer1.jpg",
            lambda: _make_wood(512, 512, (62, 26, 12), (126, 62, 28), ring_scale=16.0, seed=3),
            tint=(1.04, 0.90, 0.82),
        ),
        "hallway_parquet": _load_downloaded_or_fallback(
            "herringbone_parquet.jpg",
            lambda: _make_wood(512, 512, (112, 78, 48), (166, 126, 86), ring_scale=18.0, seed=21),
        ),
        "hallway_plaster": _load_downloaded_or_fallback(
            "painted_plaster_wall.jpg",
            lambda: _make_wallpaper(with_marks=False),
            tint=(0.96, 0.94, 0.90),
        ),
        "snow_fresh": _load_downloaded_or_fallback("snow_02.jpg", _make_snow_fresh),
        "ice_path": _load_downloaded_or_fallback("asphalt_snow.jpg", _make_ice_path),
        # Custom procedural room-matched textures
        "shelf_wood": _upload_pil(_make_wood(512, 512, (42, 24, 16), (76, 46, 32), ring_scale=12.0, seed=5)),
        "clock_wood": _upload_pil(_make_wood(256, 256, (176, 136, 92), (214, 176, 128), ring_scale=9.0, seed=8)),
        "tree_bark": _upload_pil(_make_wood(256, 256, (44, 34, 28), (82, 66, 54), ring_scale=28.0, seed=15)),
        "wallpaper": _upload_pil(_make_wallpaper(with_marks=False)),
        "wallpaper_back": _upload_pil(_make_wallpaper(with_marks=True), clamp=True),
        "floor_linoleum": _upload_pil(_make_floor_linoleum()),
        "carpet_beige": _upload_pil(_make_carpet()),
        "curtain_blue": _upload_pil(_make_blue_curtain()),
        "curtain_lace": _upload_pil(_make_lace_curtain()),
        "blinds_white": _upload_pil(_make_blinds()),
        "screen_sunset": _upload_pil(_make_screen_sunset(), clamp=True),
        "screen_center": _upload_pil(_make_screen_center(), clamp=True),
        "keyboard_tex": _upload_pil(_make_keyboard_tex(), clamp=True),
        "laptop_deck": _upload_pil(_make_laptop_deck(), clamp=True),
        "chair_leather": _upload_pil(_make_chair_leather(), clamp=True),
        "clock_face": _upload_pil(_make_clock_face(), clamp=True),
        "power_front": _upload_pil(_make_power_station_front(), clamp=True),
        "bamboo_stripes": _upload_pil(_make_bamboo_stripes()),
        "wicker_white": _upload_pil(_make_wicker_white()),
        "book_spines": _upload_pil(_make_book_spines(), clamp=True),
        "kombucha_can": _upload_pil(_make_kombucha_can(), clamp=True),
        "glass_tint": _upload_pil(_make_glass_tint()),
        "frost_pattern": _upload_pil(_make_frost_pattern()),
        "pine_snow": _upload_pil(_make_pine_snow()),
        "winter_sky": _upload_pil(_make_winter_sky(), clamp=True),
        "hallway_painting": _upload_pil(_make_hallway_painting(), clamp=True),
    }
