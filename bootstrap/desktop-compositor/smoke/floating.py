import pathlib
import sys
from PIL import Image

COLOURS = {"green": (0, 255, 0), "blue": (0, 0, 255), "cyan": (0, 255, 255), "white": (255, 255, 255)}

def at(name, x, y):
    pixel = Image.open(f"{sys.argv[1]}/{name}.png").convert("RGB").getpixel((x, y))
    return next((key for key, value in COLOURS.items() if all(abs(a - b) < 60 for a, b in zip(pixel, value))), pixel)

def window(name, x, y, width=600, height=400):
    """A window exactly there, with the desktop around it."""
    inside = [at(name, *point) for point in ((x + 20, y + 40), (x + width - 20, y + 40), (x + 20, y + height - 10), (x + width - 20, y + height - 10))]
    assert inside == ["green"] * 4, (name, inside)
    outside = [at(name, *point) for point in ((x - 20, y + 60), (x + width + 20, y + 60), (x + 60, y + height + 20), (x + 60, y - 20))
               if 0 <= point[0] < 1280 and 0 <= point[1] < 720]
    assert outside == ["blue"] * len(outside), (name, outside)

if sys.argv[2:] == ["map"]:
    # For a log: each letter is 20 by 40 points.
    for picture in sorted(pathlib.Path(sys.argv[1]).glob("*.png"), key=lambda path: path.stat().st_mtime):
        print(picture.stem)
        for y in range(20, 720, 40):
            print("".join(colour[0] if isinstance(colour := at(picture.stem, x, y), str) else "?" for x in range(10, 1280, 20)))
    sys.exit()

window("opened", 340, 140)
for name in ("moved", "back", "restored", "minimize-asked", "shown"):
    window(name, 130, 40)
window("bottom", 130, 280)
for name in ("maximized", "by-key"):
    window(name, 0, 0, 1280, 680)
assert at("hidden", 300, 200) == "blue"
assert at("dialog", 640, 400) == "cyan" and at("dialog", 200, 300) == "green"
assert at("first-in-front", 640, 400) == "green" and at("first-in-front", 760, 430) == "cyan", at("first-in-front", 760, 430)
window("dialog-closed", 130, 40)
assert [at("early", *point) for point in ((5, 5), (1270, 5), (640, 340), (1270, 710))] == ["cyan"] * 4
window("early-closed", 130, 40)
corners = ((5, 60), (1275, 60), (5, 670), (1275, 670))
assert [at("stubborn", *point) for point in corners] == ["cyan"] * 4 and at("stubborn", 640, 700) == "blue"
assert [at("large-maximized", *point) for point in corners] == ["cyan"] * 4
for name in ("large", "large-restored"):
    assert [at(name, *point) for point in ((70, 100), (1210, 100), (70, 640), (1210, 640))] == ["cyan"] * 4, name
    assert [at(name, *point) for point in ((40, 100), (1240, 100), (640, 664))] == ["blue"] * 3, name
window("wider", 130, 40, 700)
window("narrower", 230, 40)
window("smaller", 230, 40, 500, 200)
print("floating ok")
