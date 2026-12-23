"""
assets.py - draws all of Sawaari's pictures with Pillow (no image files needed).

Everything is drawn 4x bigger and then shrunk ("supersampling"), which gives smooth,
anti-aliased edges. Shapes are described in a small unit grid (e.g. 100 x 50 for a car)
and scaled to the requested size, so one drawing works at any size.
"""

from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

SS = 4  # supersampling factor

# Colour names stored in the database -> real colours for drawing the vehicle
VEHICLE_COLOURS = {
    "white": "#F2F2F2", "silver": "#BFC6CE", "grey": "#8A9199", "gray": "#8A9199", "black": "#2E2E33",
    "red": "#E53935", "blue": "#1E88E5", "green": "#43A047", "yellow": "#FFC107", "orange": "#FB8C00",
    "brown": "#8D6E63", "maroon": "#8E2430", "gold": "#D4AF37",
}


def colour_for(name, default="#FFC107"):
    return VEHICLE_COLOURS.get((name or "").strip().lower(), default)


def _rgb(hex_colour):
    h = hex_colour.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _shade(hex_colour, factor):
    """factor < 1 darkens, > 1 lightens."""
    r, g, b = _rgb(hex_colour)
    if factor < 1:
        return "#%02x%02x%02x" % tuple(int(c * factor) for c in (r, g, b))
    return "#%02x%02x%02x" % tuple(int(c + (255 - c) * (factor - 1)) for c in (r, g, b))


class _Pen:
    """Draws in unit coordinates (ux x uy grid) onto a supersampled canvas."""

    def __init__(self, img, ux, uy, ox=0, oy=0, scale=None):
        self.d = ImageDraw.Draw(img)
        self.k = scale or img.width / ux
        self.ox, self.oy = ox, oy

    def _p(self, *coords):
        return [(self.ox + x * self.k, self.oy + y * self.k) for x, y in zip(coords[::2], coords[1::2])]

    def rrect(self, x0, y0, x1, y1, r, **kw):
        (a, b), (c, d) = self._p(x0, y0, x1, y1)
        self.d.rounded_rectangle((a, b, c, d), radius=r * self.k, **kw)

    def ellipse(self, x0, y0, x1, y1, **kw):
        (a, b), (c, d) = self._p(x0, y0, x1, y1)
        self.d.ellipse((a, b, c, d), **kw)

    def circle(self, cx, cy, r, **kw):
        self.ellipse(cx - r, cy - r, cx + r, cy + r, **kw)

    def poly(self, points, **kw):
        self.d.polygon(self._p(*[v for p in points for v in p]), **kw)

    def line(self, points, width, **kw):
        self.d.line(self._p(*[v for p in points for v in p]), width=int(width * self.k), **kw)


# ---------------------------------------------------------------- vehicles
def _draw_car(pen, colour):
    dark, light = _shade(colour, 0.72), _shade(colour, 1.25)
    pen.ellipse(6, 43, 94, 50, fill=(0, 0, 0, 70))                                 # shadow
    pen.poly([(20, 23), (31, 8), (67, 8), (81, 23)], fill=colour, outline=dark, width=1)  # cabin
    pen.rrect(4, 21, 96, 41, 7, fill=colour, outline=dark, width=max(1, int(pen.k * 0.6)))  # body
    pen.rrect(6, 23, 94, 26, 1.5, fill=light)                                       # shine line
    pen.poly([(25, 22), (34, 11), (48, 11), (48, 22)], fill="#BEE3F8")              # windows
    pen.poly([(51, 22), (51, 11), (65, 11), (75, 22)], fill="#BEE3F8")
    pen.line([(49.5, 23), (49.5, 39)], 0.8, fill=dark)                              # door line
    pen.rrect(88, 27, 96, 31, 1.5, fill="#FFF1A8")                                  # headlight
    pen.rrect(4, 27, 9, 31, 1.5, fill="#FF5252")                                    # tail light
    for cx in (26, 74):                                                             # wheels
        pen.circle(cx, 40, 8.5, fill="#1F1F1F")
        pen.circle(cx, 40, 4, fill="#C9CED6")
        pen.circle(cx, 40, 1.5, fill="#6B7280")


def _draw_scooter(pen, colour):
    dark = _shade(colour, 0.72)
    pen.ellipse(6, 54, 94, 60, fill=(0, 0, 0, 70))
    for cx in (22, 78):
        pen.circle(cx, 48, 10, fill="#1F1F1F")
        pen.circle(cx, 48, 4.5, fill="#C9CED6")
    pen.ellipse(6, 22, 50, 46, fill=colour, outline=dark, width=1)                 # rear body
    pen.rrect(34, 38, 72, 45, 3, fill=dark)                                         # foot deck
    pen.poly([(64, 45), (73, 12), (81, 12), (75, 45)], fill=colour, outline=dark)   # front column
    pen.rrect(12, 17, 44, 24, 3, fill="#2B2B2B")                                    # seat
    pen.line([(68, 11), (88, 9)], 3, fill="#2B2B2B")                                # handlebar
    pen.circle(83, 16, 3.5, fill="#FFF1A8")                                         # headlight
    pen.ellipse(44, 26, 54, 32, fill=_shade(colour, 1.3))                           # shine


def _draw_bike(pen, colour):
    dark = _shade(colour, 0.72)
    pen.ellipse(4, 56, 96, 62, fill=(0, 0, 0, 70))
    for cx in (20, 80):
        pen.circle(cx, 47, 12.5, fill="#1F1F1F")
        pen.circle(cx, 47, 5, fill="#C9CED6")
    pen.line([(20, 47), (42, 34), (60, 34), (80, 47)], 3, fill="#4B5563")          # frame
    pen.rrect(40, 31, 60, 43, 3, fill="#6B7280")                                    # engine
    pen.line([(80, 47), (70, 14)], 3, fill="#4B5563")                               # fork
    pen.rrect(38, 18, 64, 30, 6, fill=colour, outline=dark, width=1)                # tank
    pen.rrect(16, 22, 42, 28, 3, fill="#2B2B2B")                                    # seat
    pen.line([(64, 13), (80, 11)], 3, fill="#2B2B2B")                               # handlebar
    pen.circle(76, 19, 4, fill="#FFF1A8")                                           # headlight


@lru_cache(maxsize=64)
def vehicle(kind, colour="#FFC107", width=180):
    """kind: 'car', 'scooter' or 'bike'. Returns an RGBA image `width` px wide."""
    ux, uy = (100, 50) if kind == "car" else (100, 62)
    height = int(width * uy / ux)
    img = Image.new("RGBA", (width * SS, height * SS), (0, 0, 0, 0))
    pen = _Pen(img, ux, uy)
    {"car": _draw_car, "scooter": _draw_scooter, "bike": _draw_bike}[kind](pen, colour)
    return img.resize((width, height), Image.LANCZOS)


def _pin(pen, cx, cy, r, colour):
    """Map pin (teardrop with a white dot)."""
    pen.poly([(cx - r * 0.85, cy + r * 0.35), (cx, cy + r * 2.2), (cx + r * 0.85, cy + r * 0.35)], fill=colour)
    pen.circle(cx, cy, r, fill=colour)
    pen.circle(cx, cy, r * 0.42, fill="white")


# ---------------------------------------------------------------- fonts & gradients
def _font(size, bold=True):
    names = (["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"] if bold
             else ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"])
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size)  # Pillow 10.1+
    except TypeError:
        return ImageFont.load_default()


def _gradient(width, height, c1, c2):
    """Diagonal gradient from c1 (top-left) to c2 (bottom-right)."""
    a, b = _rgb(c1), _rgb(c2)
    small = Image.new("RGB", (64, 64))
    px = small.load()
    for y in range(64):
        for x in range(64):
            t = (x + y) / 126
            px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return small.resize((width, height), Image.BICUBIC).convert("RGBA")


def _rounded(img, radius):
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius=radius, fill=255)
    img.putalpha(mask)
    return img


# ---------------------------------------------------------------- banners & scenes
@lru_cache(maxsize=32)
def banner(title, subtitle, c1, c2, art="car", width=920, height=118, scale=2):
    """Gradient page header with title text and a vehicle illustration on the right.
    Drawn at `scale`x for sharpness on high-DPI screens; show it at (width, height)."""
    w, h = width * scale, height * scale
    img = _gradient(w, h, c1, c2)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))  # see-through parts go on a layer, then get blended
    d = ImageDraw.Draw(layer)
    # soft decorative circles
    for cx, cy, r, a in [(w * 0.78, -h * 0.2, h * 0.9, 38), (w * 0.95, h * 1.1, h * 0.7, 30), (w * 0.55, h * 1.3, h * 0.6, 22)]:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, a))
    # text
    k = min(1.0, height / 118)  # shrink the text on shorter banners so the subtitle never gets cut off
    title_font, sub_font = _font(int(30 * k * scale)), _font(int(15 * max(k, 0.85) * scale), bold=False)
    d.text((34 * scale + 2, h * 0.17 + 2), title, font=title_font, fill=(0, 0, 0, 60))
    d.text((34 * scale, h * 0.17), title, font=title_font, fill="white")
    d.text((35 * scale, h * 0.58), subtitle, font=sub_font, fill=(255, 255, 255, 235))
    img.alpha_composite(layer)
    # illustration
    if art:
        vw = int(h * 1.55)
        pic = vehicle("car" if art == "car" else art, "#FFFFFF" if art == "car" else "#FFD54F", vw)
        img.alpha_composite(pic, (w - vw - 30 * scale, h - pic.height - 8 * scale))
    return _rounded(img, 18 * scale)


@lru_cache(maxsize=4)
def hero_scene(width=560, height=330, scale=2):
    """Login-screen illustration: sunset city, road, a cab, a scooter and map pins."""
    w, h = width * scale, height * scale
    img = _gradient(w, h, "#FF8A00", "#E52E71")
    scene = Image.new("RGBA", img.size, (0, 0, 0, 0))  # see-through parts go on a layer, then get blended
    d = ImageDraw.Draw(scene)
    d.ellipse((w * 0.62, h * 0.10, w * 0.62 + h * 0.34, h * 0.10 + h * 0.34), fill=(255, 236, 179, 230))  # sun
    # skyline
    x, sky = 0, (122, 26, 82, 170)
    heights = [0.38, 0.52, 0.30, 0.62, 0.45, 0.70, 0.40, 0.55, 0.33, 0.60, 0.47, 0.36]
    bw = w / len(heights)
    for i, fh in enumerate(heights):
        top = h * (0.68 - fh * 0.6)
        d.rectangle((x, top, x + bw * 0.86, h * 0.70), fill=sky)
        for wy in range(int(top + 10 * scale), int(h * 0.66), 16 * scale):  # lit windows
            for wx in (x + bw * 0.2, x + bw * 0.5):
                if (i + wy // 7) % 3:
                    d.rectangle((wx, wy, wx + 5 * scale, wy + 7 * scale), fill=(255, 220, 150, 150))
        x += bw
    img.alpha_composite(scene)
    d = ImageDraw.Draw(img)
    # road
    d.rectangle((0, h * 0.70, w, h), fill="#2B2B33")
    d.rectangle((0, h * 0.70, w, h * 0.72), fill="#4A4A55")
    for rx in range(0, w, 60 * scale):
        d.rounded_rectangle((rx + 10 * scale, h * 0.85, rx + 40 * scale, h * 0.865), radius=3 * scale, fill="#FFC107")
    # vehicles
    cab = vehicle("car", "#FFC107", int(w * 0.36))
    img.alpha_composite(cab, (int(w * 0.40), int(h * 0.93 - cab.height)))
    scooter = vehicle("scooter", "#4FC3F7", int(w * 0.17))
    img.alpha_composite(scooter, (int(w * 0.10), int(h * 0.95 - scooter.height)))
    # route pins
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    pen = _Pen(layer, 100, 100 * h / w)
    _pin(pen, 14, 10, 3.2, "#22C55E")
    _pin(pen, 88, 14, 3.2, "#EF4444")
    pen.line([(14, 14), (30, 22), (50, 16), (70, 24), (88, 18)], 0.7, fill=(255, 255, 255, 200))
    img.alpha_composite(layer)
    return _rounded(img, 22 * scale)


@lru_cache(maxsize=4)
def logo(size=40):
    """Small yellow-cab logo for the sidebar."""
    img = Image.new("RGBA", (size * SS, size * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, size * SS - 1, size * SS - 1), radius=size * SS * 0.28, fill="#FFC107")
    car = vehicle("car", "#111111", int(size * SS * 0.8))
    img.alpha_composite(car, ((img.width - car.width) // 2, (img.height - car.height) // 2 + SS))
    return img.resize((size, size), Image.LANCZOS)
