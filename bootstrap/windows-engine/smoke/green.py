#!/usr/bin/env python3
"""The Windows window is on the screen: green.py PICTURE.png"""
import sys

from PIL import Image

picture = Image.open(sys.argv[1]).convert("RGB")
pixels = picture.width * picture.height
green = sum(count for count, color in picture.getcolors(pixels) if color == (0, 255, 0))
print(f"{sys.argv[1]}: {100 * green // pixels}% green")
if green < pixels // 4:
    sys.exit("the Windows program is not on the screen")
title = picture.getpixel((picture.width // 2, 10))
if title != (233, 238, 237):
    sys.exit(f"the title is not the one of OrdaX: {title}")
