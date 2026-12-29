import sys
from PIL import Image

def box(name):
    """The rectangle of the green guest over the blue desktop, or None."""
    image = Image.open(f"{sys.argv[1]}/{name}.png").convert("RGB")
    green = image.split()[1].point(lambda value: 255 if value > 200 else 0)
    print(name, image.size, green.getbbox())
    return image, green.getbbox()

for name in ("hidden", "refused", "gone"):
    image, found = box(name)
    assert found is None, name
    assert image.getpixel((image.width // 2, image.height - 5))[2] > 200, "the desktop must be there"
assert box("shown")[1] == (100, 0, 1000, 600)
assert box("moved")[1] == (0, 50, 1280, 550)
print("area ok")
