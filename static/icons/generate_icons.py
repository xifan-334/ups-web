"""Generate PWA icons for ups-web - lightning bolt on blue background"""
import os, math
from PIL import Image, ImageDraw, ImageFont

SIZES = [192, 512]
COLOR_BG = "#2563EB"
COLOR_FG = "#FFFFFF"
OUT_DIR = os.path.dirname(__file__)

def draw_lightning(draw, cx, cy, size):
    """Draw a lightning bolt centered at (cx, cy), fitting within size*0.5 radius"""
    r = size * 0.35
    # Lightning bolt points (scaled to unit then to radius)
    pts = [
        (0.02, -1.0),   # top
        (0.42, -0.25),  # right notch
        (0.12, -0.20),  # inner step
        (0.35, 0.25),   # mid-right
        (-0.02, 0.95),  # bottom tip
        (-0.15, 0.30),  # inner step left
        (0.05, 0.25),   # notch
        (-0.18, -0.30), # left mid
    ]
    pts = [(cx + x * r, cy + y * r) for x, y in pts]
    draw.polygon(pts, fill=COLOR_FG)

def create_icon(size):
    img = Image.new("RGBA", (size, size), COLOR_BG)
    draw = ImageDraw.Draw(img)
    cx, cy = size // 2, size // 2
    draw_lightning(draw, cx, cy, size)
    
    # Rounded corners
    mask = Image.new("L", (size, size), 0)
    mask_draw = ImageDraw.Draw(mask)
    radius = size // 6
    mask_draw.rounded_rectangle(
        [(0, 0), (size - 1, size - 1)],
        radius=radius, fill=255
    )
    result = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    result.paste(img, mask=mask)
    return result

for s in SIZES:
    icon = create_icon(s)
    path = os.path.join(OUT_DIR, f"icon-{s}.png")
    icon.save(path, "PNG")
    print(f"Created {path} ({s}x{s})")

# Also create a maskable icon (safe zone for Android adaptive icons)
maskable = create_icon(512)
# Maskable requires the icon to fill the full shape with safe padding
# Our icon already has rounded corners with bg fill
path = os.path.join(OUT_DIR, "icon-512-maskable.png")
maskable.save(path, "PNG")
print(f"Created {path} (maskable)")

# Create a small favicon-sized version
favicon = create_icon(48)
path = os.path.join(OUT_DIR, "favicon.png")
favicon.save(path, "PNG")
print(f"Created {path} (favicon)")
