import sys
from PIL import Image

COLOURS = {"red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 0, 255)}

def colour(name, x, y):
    pixel = Image.open(f"{sys.argv[1]}/{name}.png").convert("RGB").getpixel((x, y))
    return next((key for key, value in COLOURS.items() if all(abs(a - b) < 60 for a, b in zip(pixel, value))), pixel)

for name, inside in (("nobody", "blue"), ("green-by-default", "green"), ("red", "red"), ("red-smaller", "red"),
                     ("green", "green"), ("nobody-listed", "blue"), ("nobody-again", "blue")):
    assert colour(name, 700, 400) == inside, (name, colour(name, 700, 400))
    assert colour(name, 50, 400) == "blue", name
assert colour("red", 950, 550) == "red" and colour("red-smaller", 950, 550) == "blue"
print("turns ok")
