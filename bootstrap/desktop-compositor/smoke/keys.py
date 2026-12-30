import sys
from PIL import Image

def strip(name):
    """The colours of the row through the middle of the X."""
    image = Image.open(f"{sys.argv[1]}/{name}.png").convert("RGB")
    return {image.getpixel((x, 38)) for x in range(image.width // 2 - 24, image.width // 2 + 24)}

def dark(colours):
    return any(sum(colour) < 200 for colour in colours)

for name in ("no-exit", "whole", "exit-away"):
    assert not dark(strip(name)), name
assert dark(strip("exit")), strip("exit")
print("keys ok")
