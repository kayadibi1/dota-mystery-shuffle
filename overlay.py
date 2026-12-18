"""Prize pictures drawn on the real boxes after the shuffle, in a click-through window.

The window spans the primary display, stays fully transparent and is kept out of
screen capture, so the tracker never reads it. Pictures appear only after all seven
waves and hide while the camera is away from where it was at the end of the shuffle.
"""
import ctypes
from pathlib import Path
import tkinter as tk

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageTk

ICONS = Path(__file__).resolve().parent / "icons"
FILES = {"Life": "life.png", "Tome": "tome.png", "500": "gold500.png", "150": "gold150.png"}
# Picture width as a share of the distance between neighbouring boxes on screen.
SHARE = {"Life": .74, "Tome": .74, "500": .62, "150": .46}
KEY = "#010203"
user32 = ctypes.windll.user32


def load_sprites(folder=ICONS):
    return {name: Image.open(folder / file).convert("RGB")
            for name, file in FILES.items() if (folder / file).is_file()}


def font(size):
    try:
        return ImageFont.truetype("segoeuib.ttf", size)
    except OSError:
        return ImageFont.load_default()


def badge(label, side, sprites):
    """Opaque square picture of the prize. Coins also show their amount.
    Never more than 1.4x the picture's own size, so it stays sharp on large screens."""
    sprite = sprites.get(label)
    if sprite is not None:
        side = min(side, sprite.width*1.4)
    side = max(16, int(side))
    image = Image.new("RGB", (side, side), (16, 22, 30))
    draw = ImageDraw.Draw(image)
    if sprite is not None:
        image.paste(sprite.resize((side-2, side-2), Image.Resampling.LANCZOS), (1, 1))
    else:
        draw.text((side/2, side/2), "?", font=font(int(side*.6)), fill=(236, 242, 248), anchor="mm")
    if label in ("500", "150"):
        draw.text((side/2, side-2), label, font=font(max(9, int(side*.3))), fill=(255, 214, 102),
                  anchor="md", stroke_width=max(1, side//28), stroke_fill=(10, 12, 16))
    draw.rectangle((0, 0, side-1, side-1), outline=(150, 160, 172))
    return image


def layout(points, labels):
    """(x, y, side, label) for each box, sized from the local spacing of the boxes."""
    pts = np.float32(points).reshape(4, 6, 2)
    gaps = np.linalg.norm(np.diff(pts, axis=1), axis=2)
    pitch = np.concatenate([gaps[:, :1], (gaps[:, 1:]+gaps[:, :-1])/2, gaps[:, -1:]], axis=1).ravel()
    return [(float(x), float(y), float(p*SHARE.get(str(name), .4)), str(name))
            for (x, y), p, name in zip(np.float32(points), pitch, labels)]


def thumbnail(image):
    """Small grey copy of a screen region for camera checks."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY if image.shape[2] == 4 else cv2.COLOR_BGR2GRAY)
    height = max(16, round(gray.shape[0]*256/gray.shape[1]))
    return cv2.resize(gray, (256, height), interpolation=cv2.INTER_AREA).astype(np.float32)


def camera_still(reference, current, tolerance=2., response=.06):
    """True while the view matches the reference: no pan beyond tolerance, no zoom.
    On footage a still camera stayed within 1.3 px with response >= .11 for 25 s
    after the shuffle; any pan or zoom gave a shift > 6 px or a response <= .07."""
    window = cv2.createHanningWindow(reference.shape[::-1], cv2.CV_32F)
    (dx, dy), score = cv2.phaseCorrelate(reference, current, window)
    return abs(dx) <= tolerance and abs(dy) <= tolerance and score >= response


class Overlay:
    def __init__(self, root, sprites, capturable=False):
        self.sprites = sprites
        self.photos = []
        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.attributes("-transparentcolor", KEY)
        width, height = root.winfo_screenwidth(), root.winfo_screenheight()
        self.window.geometry(f"{width}x{height}+0+0")
        self.canvas = tk.Canvas(self.window, width=width, height=height, bg=KEY,
                                highlightthickness=0, bd=0)
        self.canvas.pack()
        self.window.update_idletasks()
        hwnd = user32.GetParent(self.window.winfo_id()) or self.window.winfo_id()
        style = user32.GetWindowLongW(hwnd, -20)
        # Layered, click-through, no taskbar button, never takes focus.
        user32.SetWindowLongW(hwnd, -20, style | 0x80000 | 0x20 | 0x80 | 0x8000000)
        # Exclude from screen capture so the tracker reads only the game. A setting allows
        # capture for demo videos; pictures appear only after tracking, so that is safe too.
        self.excluded = not capturable and bool(user32.SetWindowDisplayAffinity(hwnd, 0x11))

    def show(self, entries, visible=True):
        self.clear()
        for x, y, side, label in entries:
            photo = ImageTk.PhotoImage(badge(label, side, self.sprites))
            self.photos.append(photo)
            self.canvas.create_image(round(x), round(y), image=photo, tags="prize")
        self.visible(visible)

    def visible(self, on):
        # Only the drawing changes. Showing or hiding the window could take focus from the game.
        self.canvas.itemconfigure("prize", state="normal" if on else "hidden")

    def clear(self):
        self.canvas.delete("prize")
        self.photos.clear()
