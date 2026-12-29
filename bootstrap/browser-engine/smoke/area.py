import sys
from PIL import Image, ImageChops

def box(name):
    """The rectangle of the green guest over the blue desktop, or None."""
    image = Image.open(f"{sys.argv[1]}/{name}.png").convert("RGB")
    red, green, blue = (band.point(lambda value, high=high: 255 if (value > 200) is high else 0)
                        for band, high in zip(image.split(), (False, True, False)))
    green = ImageChops.darker(green, ImageChops.darker(red, blue))
    print(name, image.size, green.getbbox())
    return image, green.getbbox()

for name in ("hidden", "refused", "gone"):
    image, found = box(name)
    assert found is None, name
    assert image.getpixel((image.width // 2, image.height - 5))[2] > 200, "the desktop must be there"
assert box("shown")[1] == (100, 0, 1000, 600)
assert box("moved")[1] == (0, 50, 1280, 550)
print("area ok")
