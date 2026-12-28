#!/usr/bin/env python3
"""Make searchable PDFs (and indented text) from scanned PDFs or page images.

Same idea as pdfsandwich, with images and folders as input, deskewing at any
angle, pages in columns and an optional indented text output.

A page photographed on a table is cut out and laid flat first. Then each page
follows one path: an evened-out grey copy is straightened and read by
Tesseract, the page itself is kept as close to the scan as possible, and the
words are laid over it as invisible text, in reading order.
"""

import argparse
import base64
import collections
import difflib
import gettext
import io
import itertools
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import zlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree

import numpy as np
from PIL import Image, ImageFilter, ImageOps

Image.MAX_IMAGE_PIXELS = None  # large scans are welcome
_ = gettext.translation("sandwich-py", fallback=True).gettext

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".pnm", ".ppm", ".pgm"}
MIN_CONFIDENCE = 30  # below this, a lone character at the end of a line is a speck
UNREADABLE = 50  # mean confidence of a page that may be lying on its side
NOISE = 35  # mean confidence of a line made of stray marks
STAIN = 70  # below this, a short word alone in the left margin is not text
DOUBTFUL = 85  # mean confidence below which a second reading is worth its time
WIDE_GAP = 4  # characters
SMALL_PAGE = 1600  # pixels: scans with a smaller long side are enlarged for reading
LEAST_SKEW = 0.2  # degrees: a straighter page is left untouched
NOTE_SIZE = 0.9  # footnote type is smaller than this fraction of the body type
JPEG_QUALITY = 90
PAPERS = {"a4": (595.28, 841.89), "letter": (612, 792)}  # points, upright
XHTML = "{http://www.w3.org/1999/xhtml}"
PAGE_NUMBER = re.compile(r"^[\[—-]*(\d{1,4}|[IVXLCDM]{1,8}|[ivxlcdm]{2,8})[\]—.-]*$")


class Word(NamedTuple):
    text: str
    left: float
    right: float
    confidence: float


class Line(NamedTuple):
    """A line of print. x and y place it in the text, the rest on the page."""
    x: float
    y: float
    block: object
    text: str
    size: float  # character width, a measure of the type size
    kind: str  # "head", "foot", "column", or "" for a page read in one go
    words: list
    base: float  # y of the baseline at x = 0
    slope: float
    height: float  # type size, from ascenders to descenders
    sideways: bool  # printed down the page


class Page(NamedTuple):
    """A finished PDF page: its size in points, its picture and its text layer."""
    width: float
    height: float
    picture: str  # entries of the image dictionary
    data: str  # path of the image data
    layer: bytes


def run(*command, data=None):
    """Run a program and return its output, raising with its message when it fails."""
    result = subprocess.run([str(part) for part in command], input=data, capture_output=True)
    if result.returncode:
        message = result.stderr.decode(errors="replace").strip()[-500:]
        raise RuntimeError(f"{command[0]}: {message}")
    return result.stdout


# Page preparation


def skew_angle(image):
    """Angle (degrees, -45..45) that makes the text lines horizontal."""
    gray = ImageOps.grayscale(image)
    width, height = gray.size
    # Ignore the borders: book edges and scanner shadows mislead the measure
    gray = gray.crop((width // 12, height // 12, width - width // 12, height - height // 12))

    def inked(size):
        small = gray.copy()
        small.thumbnail((size, size))
        pixels = np.asarray(small)
        return Image.fromarray(((pixels < np.median(pixels) * 0.7) * 255).astype(np.uint8))

    def sharpness(ink, angle):
        rows = np.asarray(ink.rotate(angle, expand=True), dtype=np.float64).sum(axis=1)
        return float((np.diff(rows) ** 2).sum())

    # Coarse search on a small copy, then refine on a larger one
    small, large = inked(450), inked(900)
    coarse = max(range(-45, 46), key=lambda a: sharpness(small, a))
    near = max((coarse + step / 2 for step in range(-3, 4)), key=lambda a: sharpness(large, a))
    return max((near + step / 10 for step in range(-3, 4)), key=lambda a: sharpness(large, a))


def pnm(image):
    """The image as uncompressed bytes, the fastest format to hand over."""
    data = io.BytesIO()
    image.save(data, "PPM")
    return data.getvalue()


def quarter_turn(image):
    """Quarter turns (0, 90, 180, 270) Tesseract says the page still needs."""
    report = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "0", "--dpi", "300"],
                            input=pnm(image), capture_output=True).stdout.decode()
    for line in report.splitlines():  # empty when the page has too little text to tell
        if line.startswith("Rotate:"):
            return int(line.split(":")[1])
    return 0


def rotate(image, angle, expand=True, paper=None):
    """Rotate a page, filling the corners with the colour of its paper."""
    if not angle:
        return image
    if paper is None:
        pixels = np.asarray(image.reduce(4))
        paper = tuple(int(v) for v in np.median(pixels.reshape(-1, 3), axis=0)) \
            if image.mode == "RGB" else int(np.median(pixels))
    return image.rotate(angle, resample=Image.BICUBIC, expand=expand, fillcolor=paper)


def bare_colours(image, longest=1000):
    """Colours (log) of a reduced copy with the print wiped off, where print was, and its scale."""
    step = max(1, round(max(image.size) / longest))
    seen = bare = np.asarray(image.reduce(step).convert("RGB"), np.float32)
    for pick, after in ((np.maximum, True), (np.minimum, False)):  # over 8 pixels each way
        for axis in (0, 1):
            for shift in (1, 2, 4):
                ends = [(0, 0)] * 3
                ends[axis] = (0, shift) if after else (shift, 0)
                moved = np.pad(bare, ends, "edge")
                bare = pick(bare, np.take(moved, np.arange(bare.shape[axis]) + shift * after, axis))
    inked = ((seen < 0.6 * bare) & (bare - seen > 40)).all(axis=2)  # more than noise
    return np.log(bare + 8), inked, step


def side_contrast(colours, reach):
    """What changes at each point from its left to its right."""
    change = np.zeros_like(colours)
    change[:, reach:-reach] = colours[:, 2 * reach:] - colours[:, :-2 * reach]
    return np.clip(change, -0.5, 0.5)


def rough_edge(change, second):
    """Line x = a + b * y that best parts a tiny copy, in one of its halves, or None."""
    height, width = change.shape[:2]
    ends = np.arange(-width // 5, width + width // 5)
    first, last = (axis.ravel() for axis in np.meshgrid(ends, ends))
    fit = (np.abs(first - last) < 0.5 * height) & ((first + last > width) == second)
    first, last = first[fit], last[fit]
    rows = np.arange(height)
    across = np.rint(first[:, None] + (last - first)[:, None] * (rows / (height - 1))).astype(int)
    seen = (across >= 0) & (across < width)
    found = change[rows, np.clip(across, 0, width - 1)] * seen[..., None]
    # The same change all along: the pattern of a tablecloth cancels out
    gain = np.abs(found.mean(axis=1)).max(axis=1)
    best = gain.argmax()
    if gain[best] < 0.05:  # a flat scan has no such edge
        return None
    return float(first[best]), float(last[best] - first[best]) / (height - 1)


def fine_edge(change, line, start, end):
    """The same line on a larger copy, or None if it is not the edge of a sheet."""
    height, width = change.shape[:2]
    a, b = line
    inset = 0.03 * (end - start)
    rows = np.unique(np.linspace(start + inset, end - inset, 150).astype(int))
    rows = rows[(rows >= 0) & (rows < height)]
    middle = np.rint(a + b * rows).astype(int)
    seen = (middle >= 0) & (middle < width)
    if seen.sum() < 75:  # the rest may be out of the picture
        return None
    rows, middle = rows[seen], middle[seen]
    window = np.clip(middle[:, None] + np.arange(-16, 17), 0, width - 1)
    gains = np.abs(change[rows[:, None], window]).max(axis=2)
    top = gains >= 0.95 * gains.max(axis=1, keepdims=True)
    across = (window * top).sum(axis=1) / top.sum(axis=1)
    clear = gains.max(axis=1) > 0.12  # 12 % lighter, darker or more colourful
    good = clear
    for _step in range(4):
        if good.sum() < 0.8 * len(rows):
            return None
        b, a = np.polyfit(rows[good], across[good], 1)
        good = clear & (np.abs(across - a - b * rows) < 5)
    return a, b


def corners_of(left, right, top, bottom):
    """Where the edges meet, clockwise from the top left."""
    def crossing(upright, level):  # x = a + b * y and y = c + d * x
        (a, b), (c, d) = upright, level
        x = (a + b * c) / (1 - b * d)
        return x, c + d * x

    return np.array([crossing(left, top), crossing(right, top),
                     crossing(right, bottom), crossing(left, bottom)])


def find_sheet(image):
    """Corners of a sheet of paper photographed on a table, or None for a flat scan."""
    colours, inked, step = bare_colours(image)
    height, width = (size // 10 for size in colours.shape[:2])
    if min(height, width) < 20:
        return None
    tiny = colours[:height * 10, :width * 10].reshape(height, 10, width, 10, 3).mean(axis=(1, 3))
    rough = []
    for field in (tiny, tiny.transpose(1, 0, 2)):
        change = side_contrast(field, 2)
        rough += [rough_edge(change, False), rough_edge(change, True)]
    if None in rough:
        return None
    rough = [(a * 10 + 4.5 * (1 - b), b) for a, b in rough]
    corners = corners_of(*rough)
    upright, level = side_contrast(colours, 4), side_contrast(colours.transpose(1, 0, 2), 4)
    lines = [fine_edge(change, line, *span) if span[0] < span[1] else None
             for change, line, span in zip(
                 (upright, upright, level, level), rough,
                 (corners[[0, 3], 1], corners[[1, 2], 1], corners[[0, 1], 0], corners[[3, 2], 0]))]
    if None in lines:
        return None
    # Print around it means that it is only a box or a picture on the page
    (left, right, top, bottom), margin = lines, 6
    y, x = np.nonzero(inked)
    around = ((x < left[0] + left[1] * y - margin) | (x > right[0] + right[1] * y + margin)
              | (y < top[0] + top[1] * x - margin) | (y > bottom[0] + bottom[1] * x + margin))
    corners = (corners_of(*lines) + 0.5) * step
    x, y = corners.T
    area = 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
    return corners if area > 0.3 * image.width * image.height and around.sum() < 100 else None


def lay_flat(image, corners):
    """The sheet alone, seen from above, as a rectangle."""
    top, right, bottom, left = np.hypot(*(np.roll(corners, -1, axis=0) - corners).T)
    width, height = max(top, bottom), max(left, right)
    # Leave out a thin border, where the edge of the sheet is not quite straight
    centre = corners.mean(axis=0)
    corners = centre + (corners - centre) * 0.992
    width, height = round(width * 0.992), round(height * 0.992)
    left, top = corners[[0, 3], 0].mean(), corners[[0, 1], 1].mean()
    upright = np.array([(left, top), (left + width, top), (left + width, top + height), (left, top + height)])
    if np.abs(upright - corners).max() < 0.003 * max(width, height):  # already straight
        left, top = round(left), round(top)
        return image.crop((left, top, left + width, top + height))
    system, target = [], []
    for (u, v), (x, y) in zip(((0, 0), (width, 0), (width, height), (0, height)), corners):
        system += [(u, v, 1, 0, 0, 0, -u * x, -v * x), (0, 0, 0, u, v, 1, -u * y, -v * y)]
        target += [x, y]
    return image.transform((width, height), Image.PERSPECTIVE, np.linalg.solve(system, target),
                           Image.BICUBIC)


def clean(image, work):
    """Remove dark edges and noise with unpaper."""
    source, target = work / "raw.ppm", work / "clean.ppm"
    image.save(source)
    run("unpaper", "--overwrite", "--no-grayfilter", "--layout", "single", source, target)
    with Image.open(target) as cleaned:
        return cleaned.convert(image.mode)


def flatten(image):
    """Grey copy on an even white paper, whatever the shadows and the paper colour."""
    grey = ImageOps.grayscale(image)
    # The paper is what remains once the ink is wiped off, on a small copy. The
    # window is wider than the strokes of a title, which would fade otherwise
    step = max(2, round(max(grey.size) / 440))
    paper = grey.reduce(step).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(3))
    paper = np.asarray(paper.resize(grey.size, Image.BILINEAR), np.float32)
    level = np.asarray(grey, np.float32) * 255 / np.maximum(paper, 1)
    return Image.fromarray(np.minimum(level, 255).astype(np.uint8))


def smooth_grain(image):
    """The page without the grain of a photo taken in the dark. Others are left alone."""
    grey = np.asarray(ImageOps.grayscale(image), np.float32)[::3]
    grain = np.median(np.abs(np.diff(grey, axis=1))) / max(1, np.median(grey))
    return image.filter(ImageFilter.GaussianBlur(1.1)) if grain > 0.03 else image


def brighten(image):
    """The page in black ink on white paper, with its colours and pictures."""
    image = smooth_grain(image)
    step = max(2, round(max(image.size) / 440))
    small = ImageOps.grayscale(image).reduce(step)
    # The light on the paper, once the ink and small pictures are filled in. It
    # is bounded, or large dark pictures would turn white like shadows
    light = small.filter(ImageFilter.MaxFilter(31)).filter(ImageFilter.MinFilter(31))
    light = np.asarray(light.filter(ImageFilter.GaussianBlur(4)), np.float32)
    light = np.maximum(light, max(1, 0.35 * np.percentile(light, 90)))
    # One tint for the whole paper: measured on the spot, it would shift the colours
    colours = np.asarray(image.reduce(step), np.float32).reshape(*light.shape, -1)
    blank = np.asarray(small, np.float32) > 0.9 * light
    tint = np.median((colours / light[..., None])[blank], axis=0) if blank.any() else 1
    light = np.asarray(Image.fromarray(light).resize(image.size, Image.BILINEAR))
    level = np.asarray(image, np.float32).reshape(*light.shape, -1) / (light[..., None] * tint)

    # Stretch what lies between the paper and the heart of the letters, on a sample. Large
    # dark pictures hold deeper blacks than letters, and so keep their shades
    sample = level[::3, ::3].reshape(-1, level.shape[2])
    shade = sample.mean(axis=1)
    paper = shade[shade > 0.8]
    spread = np.median(paper) - np.percentile(paper, 16) if paper.size else 0
    white = min(max(1 - 2.5 * spread, 0.8), 0.94)
    ink = shade[shade < (1 + np.percentile(shade, 0.1)) / 2]
    if ink.size:
        dark = min(np.percentile(shade, 2), np.percentile(ink, 30), 0.6)
        black = np.median(sample[shade <= dark], axis=0)  # brown ink turns black
        level = (level - black) / (white - black)
    else:
        level = level / white
    return Image.fromarray((np.clip(level, 0, 1) * 255).astype(np.uint8).squeeze())


def evenly_lit(image):
    """True when the paper has the same shade all over the page."""
    grey = ImageOps.grayscale(image)
    small = grey.reduce(max(2, round(max(grey.size) / 440)))
    low, middle = np.percentile(np.asarray(small.filter(ImageFilter.MaxFilter(9))), (10, 50))
    return low > 0.98 * middle


def rescale(image, dpi):
    """Bring a page to a size Tesseract reads well. Return it with the factor used."""
    longest = max(image.size)
    if longest < SMALL_PAGE:
        factor = max(2, round(SMALL_PAGE / longest))
        big = image.resize((image.width * factor, image.height * factor), Image.BICUBIC)
        # Soft edges read better than the stair steps of an enlarged scan
        return big.filter(ImageFilter.GaussianBlur(1)), factor
    if dpi >= 500:
        return image.reduce(2), 0.5
    return image, 1


def is_two_tone(image):
    """True for a black and white scan, which stays small as a 1-bit page."""
    levels = ImageOps.grayscale(image).histogram()
    return sum(levels[:40]) + sum(levels[216:]) > 0.99 * sum(levels)


def straight_strokes(dark, length, thick=9):
    """Mask of the vertical rules: long, thin and unbroken strokes."""
    height, width = dark.shape
    mask = np.zeros_like(dark)
    if height <= length:
        return mask
    # A rule may lean a little: accept a dark pixel on either side
    near = dark.copy()
    near[:, 1:] |= dark[:, :-1]
    near[:, :-1] |= dark[:, 1:]
    count = np.zeros((height + 1, width), np.int32)
    np.cumsum(near, axis=0, out=count[1:])
    tops, columns = np.nonzero(count[length:] - count[:-length] >= 0.95 * length)
    if not tops.size:
        return mask
    steps = np.zeros((height + 1, width), np.int32)
    np.add.at(steps, (tops, columns), 1)
    np.add.at(steps, (tops + length, columns), -1)
    mask = np.cumsum(steps, axis=0)[:height] > 0
    # Leave out what is too thick for a rule: pictures, stems of large letters
    span = thick + 3
    if width > span:
        count = np.zeros((height, width + 1), np.int32)
        np.cumsum(mask, axis=1, out=count[:, 1:])
        solid = count[:, span:] - count[:, :-span] == span
        thick_parts = np.zeros_like(mask)
        for shift in range(span):
            thick_parts[:, shift:shift + solid.shape[1]] |= solid
        mask &= ~thick_parts
    return mask & ~between_ink(mask, dark, length, span)


def between_ink(mask, dark, length, span):
    """The parts of the vertical strokes in mask that have ink along both sides.

    A rule stands in the white. A stroke that runs through a row of bold letters,
    or between two lines of white text on a dark band, is no rule.
    """
    height, width = mask.shape
    rows, columns = np.nonzero(mask)
    cells = height // length + 1, width // span + 1
    place = rows // length * cells[1] + columns // span
    inked = np.ones(cells, bool)
    for side in (-1, 1):
        edge = ~mask[rows, np.clip(columns + side, 0, width - 1)]
        touching = dark[rows[edge], np.clip(columns[edge] + 4 * side, 0, width - 1)]
        count, ink = (np.bincount(place[edge], weights, inked.size).reshape(cells)
                      for weights in (None, touching))
        inked &= ink > 0.3 * count
    inked[:, 1:] |= inked[:, :-1].copy()  # a stroke may stand across two cells
    inked[:, :-1] |= inked[:, 1:].copy()
    found = np.zeros_like(mask)
    found[rows, columns] = inked[rows // length, columns // span]
    return found


def erase_dots(grey):
    """Wipe off the marks that stand alone: specks, and the dots that lead to a price."""
    def ink_around(dark, size):  # in a square window centred on each pixel
        reach = size // 2
        total = np.pad(dark.astype(np.int32), (reach + 1, reach)).cumsum(0).cumsum(1)
        return total[size:, size:] - total[:-size, size:] - total[size:, :-size] + total[:-size, :-size]

    pixels = np.array(grey)
    dark = pixels < 150
    dot = round(max(grey.size) * 0.004) | 1
    near = ink_around(dark, dot)
    alone = dark & (near == ink_around(dark, round(dot * 2.4) | 1))
    pixels[ink_around(alone, 3) > 0] = 255
    return Image.fromarray(pixels)


def erase_rules(grey):
    """Paint out the rules between columns and in tables: they read as stray bars."""
    pixels = np.array(grey)
    dark = pixels < 160
    length = max(90, int(pixels.shape[0] * 0.03))
    rules = straight_strokes(dark, length) | straight_strokes(dark.T, length * 3 // 2).T
    if not rules.any():
        return grey
    for axis in (0, 1):  # their soft edges go too
        rules = rules | np.roll(rules, 1, axis) | np.roll(rules, -1, axis)
    pixels[rules] = 255
    return Image.fromarray(pixels)


def split_sheet(image):
    """Find the gutter of a two-page scan: return the left and right page boxes."""
    dark = (np.asarray(ImageOps.grayscale(image)) < 128).mean(axis=0)
    low, high = int(image.width * 0.35), int(image.width * 0.65)
    shadow = [x for x in range(low, high) if dark[x] > 0.5]
    if shadow:  # the dark gutter of a book: drop it, ragged edges included
        start = end = max(shadow, key=lambda x: dark[x])
        while start > low and dark[start - 1] > 0.02:
            start -= 1
        while end < high and dark[end + 1] > 0.02:
            end += 1
        left, right = start - 3, end + 4
    else:  # otherwise cut in the middle of the widest empty strip
        strips = [list(g) for empty, g in itertools.groupby(range(low, high), lambda x: dark[x] < 0.005)
                  if empty]
        middle = max(strips, key=len) if strips else [image.width // 2]
        left = right = middle[len(middle) // 2]
    return [(0, 0, left, image.height), (right, 0, image.width, image.height)]


# Columns


def runs(flags):
    """(start, end) of each run of true values."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], flags.astype(np.int8), [0]))))
    return list(zip(edges[::2], edges[1::2]))


def find_columns(image):
    """Regions of a page set in columns, in reading order.

    Returns (kind, box) pairs: the running head, each column, then the foot.
    When every column has its own heading, each comes just before its column.
    Returns None when there is no gutter to be found.
    """
    grey = np.asarray(ImageOps.grayscale(image))
    dark = grey < 0.65 * np.median(grey)
    height, width = dark.shape
    body = dark[int(height * 0.15):int(height * 0.85)].mean(axis=0)
    inked = np.flatnonzero((body > 0.03) & (body < 0.5))
    if not inked.size:
        return None
    left, right = inked[0], inked[-1]
    # A gutter is a blank strip or a ruled line, well inside the text
    free = (body < 0.01) | (body > 0.5)
    strips = []
    for start, end in runs(free):
        if strips and start - strips[-1][1] <= width * 0.003:
            strips[-1][1] = end
        else:
            strips.append([start, end])
    reach = (right - left) * 0.15
    gutters = [(a, b) for a, b in strips
               if b - a >= width * 0.006 and a > left + reach and b < right - reach]
    if not gutters:
        return None

    # Head and foot run across the columns: cut them off at a wide blank row
    # The very edges of a scan are often dark: leave them out
    first, last = max(left, int(width * 0.015)), min(right, int(width * 0.985))
    text = dark[:, first:last + 1][:, ~(body[first:last + 1] > 0.5)]
    ink = text.mean(axis=1)
    quiet = np.percentile(ink, 2) + 0.003
    blank = [(a, b) for a, b in runs(ink < quiet) if a > 0 and b < height]
    inner = [b - a for a, b in blank if a > height * 0.2 and b < height * 0.8]
    usual = statistics.median(inner) if inner else height * 0.004
    rows = np.flatnonzero(ink > quiet + 0.003)
    wide = [(a, b) for a, b in blank if b - a > 1.5 * usual]
    top = next(((a + b) // 2 for a, b in wide
                if rows.size and rows[0] < a and b < height * 0.2), 0)
    bottom = next(((a + b) // 2 for a, b in reversed(wide)
                   if rows.size and rows[-1] > b and a > height * 0.85), height)

    # Keep the head and foot tight around their ink: blank paper reads as noise
    pad = int(height * 0.008)
    # Rows of print, leaving out specks thinner than any line of text
    printed = [(a, b) for a, b in runs(ink > quiet + 0.003) if b - a > height * 0.005]
    start_row = max((a for a, b in printed if b <= top), default=0)
    stop = min((b for a, b in printed if a >= bottom), default=height)

    def tight(first_row, last_row):
        across = np.flatnonzero(dark[first_row:last_row, first:last + 1].sum(axis=0) > 1)
        if not across.size:
            return (0, first_row, width, last_row)
        return (int(max(0, first + across[0] - pad)), int(first_row),
                int(min(width, first + across[-1] + pad)), int(last_row))

    columns = []
    edges = [0] + [int(x) for a, b in gutters for x in (a, b)] + [width]
    # Cut in the middle of a blank strip, on both sides of a ruled line
    for index in range(0, len(edges), 2):
        start = edges[index] if index == 0 else (edges[index - 1] + edges[index]) // 2
        end = edges[index + 1] if index + 2 == len(edges) else (edges[index + 1] + edges[index + 2]) // 2
        for a, b in gutters:
            if (body[a:b] > 0.5).any():
                rule = a + np.flatnonzero(body[a:b] > 0.5)
                if start < rule[0] < end:
                    if rule[0] - start < end - rule[-1]:
                        start = rule[-1] + 2
                    else:
                        end = rule[0] - 2
        columns.append((int(start), top, int(end), bottom))
    regions = []
    if top:
        head = tight(max(0, start_row - pad), top)
        band = dark[head[1]:head[3]]
        # One heading per column, or one line across the page?
        apart = all(band[:, a:b].sum() <= 2 for a, b in gutters) and all(
            band[:, max(head[0], box[0]):min(head[2], box[2])].sum() > 20 for box in columns)
        if not apart:
            regions.append(("head", head))
    for box in columns:
        if top and apart:
            regions.append(("head", (max(head[0], box[0]), head[1], min(head[2], box[2]), head[3])))
        regions.append(("column", box))
    if bottom < height:
        regions.append(("foot", tight(bottom, min(height, stop + pad))))
    return regions


# Reading


def tesseract(image, dpi, options, *extra):
    """Read a grey picture: its lines, without their text put together.

    The resolution matters: with a wrong one, Tesseract mixes up columns and cells.
    """
    dpi = min(2400, max(70, round(dpi)))  # what it accepts
    data = run("tesseract", "stdin", "stdout", "-l", options.lang, "--dpi", dpi, *extra, "hocr",
               data=pnm(image))
    lines = []
    for area in ElementTree.fromstring(data).iter(XHTML + "div"):
        if area.get("class") != "ocr_carea":
            continue
        for item in area.iter(XHTML + "span"):
            title = item.get("title", "")
            found = re.search(r"x_size ([\d.]+)", title)
            if not found:  # a word, not a line
                continue
            words = []
            for entry in item.iter(XHTML + "span"):
                if entry.get("class") != "ocrx_word":
                    continue
                text = tidy("".join(entry.itertext()).strip())
                box = re.search(r"bbox (\d+) \d+ (\d+) \d+; x_wconf (\d+)", entry.get("title"))
                if text and box:
                    words.append(Word(text, *map(int, box.groups())))
            # A lone doubtful character at either end is a speck
            for end in (0, -1):
                if words and len(words[end].text) == 1 and words[end].confidence < MIN_CONFIDENCE:
                    del words[end]
            if not words:
                continue
            left, top, right, bottom = map(int, re.search(
                r"bbox (\d+) (\d+) (\d+) (\d+)", title).groups())
            level = re.search(r"baseline (-?[\d.]+) (-?[\d.]+)", title)
            slope, offset = map(float, level.groups()) if level else (0.0, 0.0)
            size = sum(w.right - w.left for w in words) / sum(len(w.text) for w in words)
            lines.append(Line(words[0].left, top, area.get("id"), "", size, "", words,
                              bottom + offset - slope * left, slope, float(found.group(1)),
                              len(words) > 1 and bottom - top > right - left))
    return lines


def tidy(text):
    """One apostrophe, no ligatures and no long s, so that searches find the words."""
    text = re.sub(r"(?<=\w)[’‘](?=\w|$)", "'", text)
    return text.replace("ﬁ", "fi").replace("ﬂ", "fl").replace("ſ", "s")


def confidence(lines):
    """Mean confidence (0-100) over the characters read."""
    count = sum(len(w.text) for line in lines for w in line.words)
    return sum(len(w.text) * w.confidence for line in lines for w in line.words) / count if count else 0


def well_read(lines):
    """How much was read with some certainty: compares two readings of a page."""
    return sum(len(w.text) * (w.confidence - 50) for line in lines for w in line.words)


def drop_noise(lines):
    """Clear the lines where drawings and dot leaders were read as letters.

    They come out as many very short words, all doubtful: only the few certain
    words are kept. A stain in the margin comes out as a doubtful letter or two,
    far to the left of a line that starts where its neighbours do.
    """
    starts = {}
    for line in lines:
        starts.setdefault(line.block, []).append(line.words[0].left)
    kept = []
    for line in lines:
        words = line.words
        if (confidence([line]) < NOISE and statistics.median(len(w.text) for w in words) <= 2):
            words = [word for word in words if word.confidence >= 80]
        if (len(words) > 1 and len(words[0].text) <= 3 and words[0].confidence < STAIN
                and words[1].left - words[0].right > WIDE_GAP * line.size
                and sum(abs(x - words[1].left) < line.size for x in starts[line.block]) >= 3):
            words = words[1:]
        if words:
            kept.append(line._replace(words=words, x=words[0].left))
    return kept


def mend_rows(lines):
    """Join the pieces of a line cut at a wide blank, whose baselines meet.

    On the photo of a slanted page the end of a line stands higher than its
    start, or lower, and Tesseract may put it on a row and in a block of its own.
    """
    mended, same = [], {}
    for line in lines:
        line = line._replace(block=same.get(line.block, line.block))
        if mended:
            last = mended[-1]
            left, right = sorted((last, line), key=lambda piece: piece.words[0].left)
            start, end = left.words[-1].right, right.words[0].left
            middle = (start + end) / 2
            step = left.base + left.slope * middle - right.base - right.slope * middle
            if start < end and abs(step) < 0.3 * min(left.height, right.height):
                mended[-1] = left._replace(words=left.words + right.words, block=last.block)
                same[line.block] = last.block
                continue
        mended.append(line)

    # Blocks at the usual line spacing and on the same margin are one paragraph
    def step(a, b):
        middle = (max(a.words[0].left, b.words[0].left) + min(a.words[-1].right, b.words[-1].right)) / 2
        return b.base + b.slope * middle - a.base - a.slope * middle

    pairs = list(zip(mended, mended[1:]))
    steps = [step(a, b) for a, b in pairs if a.block == b.block]
    usual = statistics.median(steps) if len(steps) > 2 else 0
    same = {}
    for a, b in pairs:
        if a.block != b.block and 0 < step(a, b) < 1.1 * usual and abs(a.x - b.x) < 2 * a.size:
            same[b.block] = same.get(a.block, a.block)
    return [line._replace(block=same.get(line.block, line.block)) for line in mended]


def read_regions(reading, dpi, regions, options, *extra):
    """Read a page, whole or region by region. Return the lines of each part."""
    if not regions:
        return [tesseract(reading, dpi, options, *extra)]
    pad = 30

    def read(piece):
        kind, (left, top, right, bottom) = piece
        part = ImageOps.expand(reading.crop((left, top, right, bottom)), pad, 255)
        layout = extra if kind == "column" else ("--psm", "6")
        across, down = left - pad, top - pad
        return [line._replace(
            kind=kind, x=line.x + across, y=line.y + down,
            words=[w._replace(left=w.left + across, right=w.right + across) for w in line.words],
            base=line.base + down - line.slope * across) for line in tesseract(part, dpi, options, *layout)]

    pieces = [[(kind, box)] if kind == "column" else [(kind, piece) for piece in cut_band(reading, box)]
              for kind, box in regions]
    with ThreadPoolExecutor(options.threads) as pool:
        found = pool.map(read, itertools.chain(*pieces))
        parts = [list(itertools.chain(*itertools.islice(found, len(group)))) for group in pieces]
    return [part if part[0].kind == "column" else join_rows(part) for part in parts if part]


def arrange(parts):
    """Chain the parts of a page into its lines, with their text and their place.

    Returns them with the median character width.
    """
    parts = [mend_rows(part) for part in map(drop_noise, parts) if part]
    if not parts:
        return [], 1
    width = statistics.median(
        (w.right - w.left) / len(w.text) for part in parts for line in part for w in line.words)
    parts = [set_text(part, width) for part in parts]
    columns = [part for part in parts if part[0].kind == "column"]
    if not columns:
        return list(itertools.chain(*parts)), width
    keep_gutters(columns)
    gaps = [b.y - a.y for part in columns for a, b in zip(part, part[1:])]
    spacing = statistics.median(gaps) if gaps else 3 * width

    page, last_column = [], None
    for number, part in enumerate(parts):
        kind = part[0].kind
        # A heading is placed over the column that follows, the rest by the first one
        after = parts[number + 1] if number + 1 < len(parts) else part
        own = part if kind == "column" else after if after[0].kind == "column" else columns[0]
        start, slope = left_margin(own, width / 2)
        # A gap wider than the line spacing sets the head and foot apart
        step = spacing if page and kind == page[-1].kind == "column" else 2 * spacing
        shift = page[-1].y + step - part[0].y if page else 0
        opening = part[0].block
        for line in part:
            tag = (number, line.block)
            # A column carries on from the one before: no blank line between
            if kind == "column" and line.block == opening and last_column:
                tag = last_column
            page.append(line._replace(x=max(0, line.x - start - slope * line.y),
                                      y=line.y + shift, block=tag))
        if kind == "column":
            last_column = page[-1].block
    return page, width


def cut_band(reading, box):
    """Cut a head or foot at its wide blanks, where Tesseract would imagine words."""
    left, top, right, bottom = box
    dark = np.asarray(reading.crop(box)) < 140
    pieces = []
    for start, end in runs(dark.any(axis=0)):
        if pieces and start - pieces[-1][1] < 2 * (bottom - top):
            pieces[-1][1] = end
        else:
            pieces.append([start, end])
    # Specks have no height
    return [(int(left + a), top, int(left + b), bottom) for a, b in pieces
            if dark[:, a:b].any(axis=1).sum() > 0.2 * (bottom - top)]


def join_rows(lines):
    """Join the pieces of print that stand side by side into whole lines."""
    rows = []
    for line in sorted(lines, key=lambda line: line.y):
        if rows and line.y < rows[-1][0].y + 0.5 * rows[-1][0].height:
            rows[-1].append(line)
        else:
            rows.append([line])
    joined = []
    for row in rows:
        words = sorted((word for line in row for word in line.words), key=lambda word: word.left)
        joined.append(min(row, key=lambda line: line.x)._replace(words=words, block=rows[0][0].block))
    return joined


def keep_gutters(columns):
    """Trim the word boxes that come too close to the next column.

    Viewers rebuild the reading order from the boxes: they join two columns
    whose gutter is narrower than the type is high.
    """
    for part, following in zip(columns, columns[1:]):
        start = np.percentile([line.words[0].left for line in following], 5)
        limit = start - 1.1 * statistics.median(line.height for line in part)
        for index, line in enumerate(part):
            last = line.words[-1]
            if last.right > limit:
                right = max(limit, last.left + 0.3 * (last.right - last.left))
                line.words[-1] = last._replace(right=right)


# Indented text


def join_words(words, char_width):
    """One space between words, except for wide gaps, which keep their width.

    Justified lines stretch spaces a little: only gaps over WIDE_GAP characters
    are layout (running head, page number, columns).
    """
    text = words[0].text
    for before, word in zip(words, words[1:]):
        gap = word.left - before.right
        spaces = round(gap / char_width) if gap > WIDE_GAP * char_width else 1
        text += " " * spaces + word.text
    return text


def in_cells(words, char_width):
    """The words of a table row, each at its own place so that the cells line up."""
    text = words[0].text
    for word in words[1:]:
        place = round((word.left - words[0].left) / char_width)
        if any(c.isdigit() for c in word.text):  # figures line up on the right
            place = round((word.right - words[0].left) / char_width) - len(word.text)
        text += " " * max(1, place - len(text)) + word.text
    return text


def is_row(line, char_width):
    """True for what may be a table row: wide gaps, or spaced out figures."""
    widest = max((b.left - a.right for a, b in zip(line.words, line.words[1:])), default=0)
    figures = sum(any(c.isdigit() for c in word.text) for word in line.words)
    return widest > WIDE_GAP * char_width or (
        widest > 1.8 * char_width and len(line.words) > 2 and figures >= 0.6 * len(line.words))


def set_text(lines, char_width):
    """Fill in the text of the lines, three rows in a row making a table."""
    output = []
    for table, group in itertools.groupby(lines, lambda line: is_row(line, char_width)):
        group = list(group)
        join = in_cells if table and len(group) >= 3 else join_words
        output += [line._replace(text=join(line.words, char_width)) for line in group]
    return output


def left_margin(lines, tolerance):
    """Fit x = a + b * y on the left margin, which may be slightly slanted."""
    points = np.array([(line.x, line.y) for line in lines], float)
    x, y = points[:, 0], points[:, 1]
    best = (0, x.min(), 0.0)
    first, second = np.triu_indices(len(points), 1)
    down = y[second] - y[first]
    apart = np.abs(down) >= 100
    first, second, down = first[apart], second[apart], down[apart]
    slopes = (x[second] - x[first]) / down
    steady = np.abs(slopes) <= 0.05
    starts, slopes = (x[first] - slopes * y[first])[steady], slopes[steady]
    if slopes.size:
        for some in np.array_split(np.arange(slopes.size), 1 + slopes.size // 20000):
            near = np.abs(x - starts[some, None] - slopes[some, None] * y) <= tolerance
            scores = near.sum(axis=1)
            top = int(scores.argmax())
            if scores[top] > best[0]:
                best = (int(scores[top]), starts[some[top]], slopes[some[top]])
    return float(best[1]), float(best[2])


def indented_text(lines, char_width, margin):
    """Lines with their indentation, measured from the slanted left margin."""
    start, slope = margin
    output, previous = [], None
    for line in lines:
        if previous not in (None, line.block):
            output.append("")
        indent = round((line.x - start - slope * line.y) / char_width)
        output.append(" " * max(0, indent) + line.text)
        previous = line.block
    return "".join(line + "\n" for line in output)


def count_notes(lines):
    """Number of footnote lines at the bottom of a page.

    Footnotes are the last lines of the page: set in smaller type, after a
    vertical gap wider than the usual line spacing.
    """
    if len(lines) < 4:
        return 0
    gaps = [b.y - a.y for a, b in zip(lines, lines[1:])]
    usual = statistics.median(gaps)
    for first in range(max(2, len(lines) // 4), len(lines)):
        if gaps[first - 1] <= 1.3 * usual:
            continue
        # Only lines of prose tell the size of the body: not titles, not drawings
        body = [line.size for line in lines[:first] if len(line.words) > 3]
        notes = [line.size for line in lines[first:] if len(line.words) > 1]
        if len(body) > 2 and notes and (
                statistics.median(notes) < NOTE_SIZE * statistics.median(body)):
            return len(lines) - first
    return 0


# Running heads and feet


def page_number(text):
    """Page number printed at either end of a line, or None."""
    words = text.split()
    for word in (words[0], words[-1]) if words else ():
        match = PAGE_NUMBER.match(word)
        if match:
            return match.group(1)
    return None


def title_key(text):
    """Text of a head or foot without its page number, for comparison."""
    return " ".join(w for w in text.lower().split() if not PAGE_NUMBER.match(w.upper()))


def running_lines(pages):
    """For each page, the indexes of its running heads and feet, and its numbers.

    A candidate is a heading over the columns, or the first or last line when a
    wider gap sets it apart from the body. It counts when it carries a page
    number or comes back elsewhere.
    """
    candidates = []  # (page index, line index, text)
    for index, (lines, _width) in enumerate(pages):
        if len(lines) < 3:
            continue
        gaps = [b.y - a.y for a, b in zip(lines, lines[1:])]
        usual = statistics.median(gaps)
        chosen = {number for number, line in enumerate(lines) if line.kind in ("head", "foot")}
        if gaps[0] > 1.5 * usual:
            chosen.add(0)
        # "(1) ..." at the bottom is a footnote, not a running foot
        if gaps[-1] > 1.5 * usual and not lines[-1].text.startswith("("):
            chosen.add(len(lines) - 1)
        candidates += [(index, number, lines[number].text) for number in sorted(chosen)]

    found = [(set(), []) for _page in pages]
    for index, line, text in candidates:
        key = title_key(text)
        number = page_number(text)
        repeated = key and any(
            (page, other) != (index, line)
            and difflib.SequenceMatcher(None, key, title_key(t)).ratio() > 0.8
            for page, other, t in candidates)
        if number or repeated:
            found[index][0].add(line)
            if number:
                found[index][1].append(number)
    return found


ROMAN = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
         (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))


def to_roman(value):
    result = ""
    for step, letters in ROMAN:
        count, value = divmod(value, step)
        result += letters * count
    return result


def from_roman(text):
    values = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    digits = [values[c] for c in text.upper()]
    return sum(-d if d < after else d for d, after in zip(digits, digits[1:] + [0]))


def fix_numbers(numbers, reach=3):
    """Repair misread page numbers from their neighbours, which must follow on."""
    parsed = []  # (arabic or roman, value - position)
    for index, number in enumerate(numbers):
        if number is None:
            parsed.append(None)
        elif number.isdigit():
            parsed.append((True, int(number) - index))
        else:
            parsed.append((False, from_roman(number) - index))

    fixed = []
    for index, number in enumerate(numbers):
        near = [p for p in parsed[max(0, index - reach):index + reach + 1] if p]
        if near:
            (arabic, shift), count = collections.Counter(near).most_common(1)[0]
            if count >= 3 and index + shift > 0:
                number = str(index + shift) if arabic else to_roman(index + shift)
        fixed.append(number)
    return fixed


def document_text(pages, strip_headers, page_marks, notes_mode):
    """Join the pages so that the text runs on from one to the next.

    Footnotes would cut sentences running over a page break, so by default
    they are moved to the end of the document.
    """
    output, notes = [], []
    found = running_lines(pages)
    numbers = fix_numbers([read[0] if read else None for _running, read in found])
    for count, ((lines, width), (running, _read), number) in enumerate(
            zip(pages, found, numbers), start=1):
        name = number or f"#{count}"
        body = [index for index in range(len(lines)) if index not in running]
        margin = left_margin([lines[i] for i in body] or lines, width / 2) if lines else (0, 0)
        below = []
        if notes_mode != "keep":
            total = count_notes([lines[i] for i in body])
            below = body[len(body) - total:]
        shown = [index for index in range(len(lines))
                 if index not in below and not (strip_headers and index in running)]
        if page_marks:
            output.append("\n" * bool(output) + _("===== page {} =====").format(name) + "\n\n")
        elif output and shown and shown[0] in running:
            output.append("\n")  # a kept running head stands apart from the previous page
        output.append(indented_text([lines[i] for i in shown], width, margin))
        if below and notes_mode == "end":
            notes.append(f"[{name}]\n" + indented_text([lines[i] for i in below], width, margin))
    if notes:
        output.append("\n" + _("===== notes =====") + "\n\n" + "\n".join(notes))
    return "".join(output)


# PDF


# The blank font of Tesseract's own PDFs (pdf.ttf, Apache licence): one empty glyph
BLANK_FONT = zlib.decompress(base64.b64decode(
    "eNpjYGRgYOBiaGBgZlDwD9Y3Crt3YgoDA6MGUDQhOTexAChnAuRPAPLl0nMq00SVHFWA/B1AvkRGamIK"
    "d8XHVCB7DRCbZQAFeJhYmIDsJ0CskpFbUsHCAAKMHUCCIyc/OZGBB8zfACTYchMrChhYGFiBfA4gXyEv"
    "MTf102uxW0D+BSDfuyC/uISBEQgZmGRA8iAWCG+YUigQz2/zlYWdA2z6+Vl/8kD0lcPLP4FoFgawuAAD"
    "EwMEAPVwMPz/D5KByINNQgZMYBEmoBQjTAcaYAaHAisDDsAKcSgW4O7v787gADEV5AaQwgZUJVCNLMhu"
    "YWAQAdkJptmAsYAMeGB6wD4FqjJUFFRkYfgD8TczgxbEvUBHicFNZ2XgBvKYGRhZOKHiYQypDEUMxQyZ"
    "DPkMecDQNWTQYzAISy0qzszPUzDUM0APBQzvAQCASzme"))
UNICODE_MAP = b"""/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
/CIDSystemInfo <</Registry (Adobe)/Ordering (UCS)/Supplement 0>> def
/CMapName /Adobe-Identity-UCS def
/CMapType 2 def
1 begincodespacerange
<0000> <FFFF>
endcodespacerange
1 beginbfrange
<0000> <FFFF> <0000>
endbfrange
endcmap
CMapName currentdict /CMap defineresource pop
end
end"""


def text_layer(lines, place, scale, page_height):
    """Invisible words over the page, one line after the other in reading order.

    place turns a point of the reading copy into a point of the page.
    """
    if not lines:
        return b""
    usual = statistics.median(line.height for line in lines)
    output = ["BT 3 Tr"]
    for line in lines:
        # Even out the type size: one line measured too tall joins two columns
        height = line.height
        if 0.7 * usual < height < 1.4 * usual:
            height = min(max(height, 0.9 * usual), usual)
        size = height * scale
        middle = (line.words[0].left + line.words[-1].right) / 2
        reach = line.words[-1].right - line.words[0].left
        level = abs(line.slope) * reach < 0.3 * height
        for word, after in itertools.zip_longest(line.words, line.words[1:]):
            right, space = word.right, 0
            if after:
                # Viewers tell columns from words by the width of the gaps: carry
                # each word up to the next one, but for a narrow space
                space = max(after.left - word.right, 1)
                if 0.2 * height < space < 1.5 * height:
                    space = 0.2 * height
                    right = after.left - space
            x, y = place(word.left, line.base + line.slope * (middle if level else word.left))
            codes = word.text.encode("utf-16-be", "replace").hex().upper()
            stretch = max(right - word.left, 1) * scale / (len(codes) / 4 * 0.5 * size) * 100
            output.append(f"/F {size:.2f} Tf {stretch:.2f} Tz 1 0 0 1 {x:.2f} {page_height - y:.2f} Tm"
                          f" <{codes}> Tj")
            if after:
                output.append(f"{space * scale / (0.5 * size) * 100:.2f} Tz <0020> Tj")
    return "\n".join(output + ["ET"]).encode()


def encode_picture(image, original=None):
    """Compress a page picture: (entries of its PDF dictionary, data).

    original is the JPEG file the image comes from, when nothing has changed.
    """
    entries = f"/Width {image.width}/Height {image.height}"
    if image.mode == "1":
        entries += "/ColorSpace/DeviceGray/BitsPerComponent 1"
        if shutil.which("jbig2"):  # a quarter smaller than fax compression
            with tempfile.NamedTemporaryFile(suffix=".png") as handle:
                image.save(handle.name)
                return entries + "/Filter/JBIG2Decode", run("jbig2", "-p", handle.name)
        packed = io.BytesIO()
        image.save(packed, "TIFF", compression="group4", strip_size=10 ** 9)
        with Image.open(packed) as strip:
            start, size = strip.tag_v2[273][0], strip.tag_v2[279][0]
        return (f"{entries}/Filter/CCITTFaxDecode/DecodeParms<</K -1/BlackIs1 true"
                f"/Columns {image.width}/Rows {image.height}>>",
                packed.getvalue()[start:start + size])
    entries += f"/ColorSpace/Device{'Gray' if image.mode == 'L' else 'RGB'}/BitsPerComponent 8/Filter/DCTDecode"
    if original:
        return entries, Path(original).read_bytes()
    packed = io.BytesIO()
    image.save(packed, "JPEG", quality=JPEG_QUALITY)
    return entries, packed.getvalue()


def on_paper(page, paper, fill=False, scale=None):
    """Size of an upright or lying sheet, then the scale and place of the page in its middle.

    The page keeps its real size, or less when the sheet is too small. It can also fill
    the sheet, or follow a scale in percent of the real size, even if that cuts its edges.
    """
    if paper == "original":
        return page.width, page.height, 1, 0, 0
    width, height = PAPERS[paper] if page.height >= page.width else PAPERS[paper][::-1]
    largest = min(width / page.width, height / page.height)
    scale = scale / 100 if scale else largest if fill else min(1, largest)
    return width, height, scale, (width - scale * page.width) / 2, (height - scale * page.height) / 2


def write_pdf(path, pages, papers):
    """Write each page on its paper (see on_paper), all sharing one blank font."""
    with open(path, "wb") as handle:
        places = {}

        def add(number, entries, data=None, packed=False):
            places[number] = handle.tell()
            if data is None:
                handle.write(f"{number} 0 obj\n<<{entries}>>\nendobj\n".encode())
                return
            if not packed:
                data, entries = zlib.compress(data), entries + "/Filter/FlateDecode"
            handle.write(f"{number} 0 obj\n<<{entries}/Length {len(data)}>>\nstream\n".encode())
            handle.write(data)
            handle.write(b"\nendstream\nendobj\n")

        handle.write(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
        first = 10  # objects 1 to 9 are shared, then three for each page
        kids = " ".join(f"{first + 3 * index} 0 R" for index in range(len(pages)))
        add(1, "/Type/Catalog/Pages 2 0 R")
        add(2, f"/Type/Pages/Count {len(pages)}/Kids[{kids}]")
        add(3, "/Type/Font/Subtype/Type0/BaseFont/GlyphLessFont/Encoding/Identity-H"
               "/DescendantFonts[4 0 R]/ToUnicode 5 0 R")
        add(4, "/Type/Font/Subtype/CIDFontType2/BaseFont/GlyphLessFont/CIDToGIDMap 6 0 R/DW 500"
               "/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/FontDescriptor 7 0 R")
        add(5, "", UNICODE_MAP)
        add(6, "", b"\0\1" * 65536)
        add(7, "/Type/FontDescriptor/FontName/GlyphLessFont/Flags 5/FontBBox[0 -220 500 780]"
               "/ItalicAngle 0/Ascent 780/Descent -220/CapHeight 780/StemV 80/FontFile2 8 0 R")
        add(8, f"/Length1 {len(BLANK_FONT)}", BLANK_FONT)
        add(9, "/Producer(sandwich-py)")
        for index, page in enumerate(pages):
            number = first + 3 * index
            width, height, scale, across, up = papers[index]
            add(number, f"/Type/Page/Parent 2 0 R/MediaBox[0 0 {width:.2f} {height:.2f}]"
                        f"/Contents {number + 1} 0 R/Resources<</XObject<</I {number + 2} 0 R>>"
                        "/Font<</F 3 0 R>>>>")
            placed = f"{scale:.5f} 0 0 {scale:.5f} {across:.2f} {up:.2f} cm\n"
            show = f"{placed}q {page.width:.2f} 0 0 {page.height:.2f} 0 0 cm /I Do Q\n".encode()
            add(number + 1, "", show + page.layer)
            add(number + 2, "/Type/XObject/Subtype/Image" + page.picture,
                Path(page.data).read_bytes(), packed=True)
        table = handle.tell()
        handle.write(f"xref\n0 {len(places) + 1}\n0000000000 65535 f \n".encode())
        for number in sorted(places):
            handle.write(b"%010d 00000 n \n" % places[number])
        handle.write(f"trailer\n<</Size {len(places) + 1}/Root 1 0 R/Info 9 0 R>>\n"
                     f"startxref\n{table}\n%%EOF\n".encode())


# One page


def scan_in_pdf(pdf, page, work):
    """The picture of a PDF page that is just one scan: (image, resolution, file).

    Its own pixels are better than a new rendering, and often fewer. Returns
    None when the page holds anything else.
    """
    rows = [row.split() for row in run(
        "pdfimages", "-list", "-f", page, "-l", page, pdf).decode().splitlines()[2:]]
    if len(rows) != 1 or rows[0][2] != "image" or not rows[0][12].isdigit():
        return None
    run("pdfimages", "-j", "-f", page, "-l", page, pdf, work / "scan")
    run("pdftoppm", "-f", page, "-l", page, "-scale-to", "800", "-singlefile", "-gray",
        pdf, work / "small")
    path = next(work.glob("scan-*"))
    with Image.open(work / "small.pgm") as shown, Image.open(path) as scan:
        if scan.mode not in ("1", "L", "RGB"):
            return None
        grid = max(1, shown.width // 16), max(1, shown.height // 16)
        wanted = np.asarray(shown.resize(grid, Image.BOX), float)
        for turn in (None, Image.ROTATE_270, Image.ROTATE_180, Image.ROTATE_90):
            image = scan.convert("L" if scan.mode == "1" else scan.mode)
            image = image if turn is None else image.transpose(turn)
            shape = shown.width / shown.height * image.height / image.width
            # A stamp or a note drawn over the scan shows as a difference
            seen = np.asarray(ImageOps.grayscale(image).resize(grid, Image.BOX), float)
            if abs(shape - 1) < 0.02 and np.abs(seen - wanted).max() < 16:
                return image, float(rows[0][12]), path if turn is None else None
    return None


def render_pdf(pdf, page, work, dpi):
    """Render a PDF page: (image, resolution)."""
    if not dpi:
        size = re.search(r"size:\s+([\d.]+) x ([\d.]+)",
                         run("pdfinfo", "-f", page, "-l", page, pdf).decode(errors="replace"))
        inches = max(map(float, size.groups())) / 72 if size else 11
        dpi = min(300, max(36, int(5000 / inches)))  # some PDFs claim to be posters
    run("pdftoppm", "-f", page, "-l", page, "-r", dpi, "-singlefile", pdf, work / "render")
    with Image.open(work / "render.ppm") as rendered:
        return rendered.convert("RGB"), dpi


def load_page(source, page, work, options):
    """Return the page image, its resolution and its JPEG file if it can be kept as is.

    Between the last two: whether the resolution is known, or only a guess.
    """
    if page is not None:
        found = scan_in_pdf(source, page, work)
        image, dpi, path = found or (*render_pdf(source, page, work, options.dpi), None)
        kept, told = path if path and path.suffix == ".jpg" else None, True
    else:
        with Image.open(source) as opened:
            turned = opened.getexif().get(0x0112, 1) != 1  # by the camera
            kept = source if opened.format == "JPEG" and opened.mode in ("L", "RGB") and not turned else None
            image = ImageOps.exif_transpose(opened).convert("L" if opened.mode in ("1", "L") else "RGB")
            tag = float(opened.info.get("dpi", (0, 0))[0])
        # Trust the resolution of an image file only if it makes a sensible page;
        # otherwise 300, but never a page smaller than a pocket book
        longest = max(image.size)
        told = options.dpi or (tag if tag and 5 <= longest / tag <= 24 else None)
        dpi = told or min(300, longest / 8)
    if options.gray and image.mode != "L":
        image, kept = ImageOps.grayscale(image), None
    return image, dpi, bool(told), kept


def looks_turned(lines):
    """True when the text is unreadable or runs down the page."""
    return bool(lines) and (confidence(lines) < UNREADABLE
                            or 2 * sum(line.sideways for line in lines) > len(lines))


def read_page(image, dpi, told, work, options, whole=True):
    """Straighten a page and read it. Told: the resolution is known, not guessed.

    Returns the page, the copy that was read, how much larger that copy is, and
    the lines with their character width. Unless whole, this is one side of a
    two-page sheet, which keeps its size.
    """
    for last_try in (False, True):
        reading, factor = rescale(flatten(image), dpi)
        angle = 0 if options.no_deskew else skew_angle(reading)
        if abs(angle) < LEAST_SKEW:
            angle = 0
        if options.clean:
            cleaned = clean(rotate(image, angle, whole), work)
            reading, factor = rescale(flatten(cleaned), dpi)
        else:
            reading = rotate(reading, angle, whole, paper=255)
        regions = find_columns(reading) if options.columns else None
        bare = erase_rules(reading)
        print_dpi = dpi * factor if told else 300

        parts = read_regions(bare, print_dpi, regions, options)
        lines = list(itertools.chain(*parts))
        if last_try or not whole or options.no_deskew or not looks_turned(lines):
            break
        turn = quarter_turn(reading)
        if not turn:
            break
        image = image.transpose({90: Image.ROTATE_270, 180: Image.ROTATE_180, 270: Image.ROTATE_90}[turn])
    if lines and confidence(lines) < DOUBTFUL:
        # Uneven print or paper: a local threshold may do better, or a wiped page
        def again(picture):
            return read_regions(picture, print_dpi, regions, options, "-c", "thresholding_method=2")

        with ThreadPoolExecutor(options.threads) as pool:
            others = pool.map(again, (bare, erase_dots(bare)))
            parts = max((parts, *others), key=lambda found: well_read(itertools.chain(*found)))
    if evenly_lit(image):
        # A clean page may lose pale type, or white type on a dark band, when it
        # is prepared: read it untouched too, and keep that if clearly better
        plain = rescale(ImageOps.grayscale(cleaned if options.clean else image), dpi)[0]
        if not options.clean:
            plain = rotate(plain, angle, whole, paper=255)
        plain = read_regions(plain, print_dpi, regions, options)
        if well_read(itertools.chain(*plain)) > 1.03 * well_read(itertools.chain(*parts)):
            parts = plain
    lines, width = arrange(parts)
    if not lines:  # a blank page: the angle was measured on specks
        return image, reading, factor, lines, width
    page = cleaned if options.clean else rotate(image, angle, whole)
    return page, reading, factor, lines, width


def process_page(job):
    """Turn one sheet into a searchable PDF page and the lines of its book pages."""
    source, page, work, options = job
    work = Path(work)
    work.mkdir()
    image, dpi, told, kept = load_page(source, page, work, options)
    black = options.bw or (is_two_tone(image) and not options.gray)
    corners = None if options.no_deskew else find_sheet(image)
    if corners is not None:  # the photo of a page
        image, kept = smooth_grain(lay_flat(image, corners)), None

    # With two pages on one sheet, each side has its own slant: straighten
    # them apart and put them back in place, without the gutter
    boxes = split_sheet(image) if options.double else [(0, 0, *image.size)]
    sheet, sheets, placed = image, [], []
    for box in boxes:
        whole = not options.double
        side, reading, factor, lines, width = read_page(
            image if whole else image.crop(box), dpi, told, work, options, whole)
        sheets.append((lines, width))
        placed.append((box, side, reading, factor, lines))
    if options.double:
        paper = np.median(np.asarray(image.reduce(4)).reshape(-1, len(image.getbands())), axis=0)
        sheet = Image.new(image.mode, image.size, tuple(int(v) for v in paper)[:len(image.getbands())])
        for box, side, *_rest in placed:
            sheet.paste(side, box[:2])
    else:
        sheet = placed[0][1]

    points = 72 / dpi
    layers = []
    for box, side, reading, factor, lines in placed:
        def place(x, y, box=box, side=side, reading=reading, factor=factor):
            return (((x - reading.width / 2) / factor + side.width / 2 + box[0]) * points,
                    ((y - reading.height / 2) / factor + side.height / 2 + box[1]) * points)
        layers.append(text_layer(lines, place, points / factor, sheet.height * points))

    if options.brighten and not black:
        sheet = brighten(sheet)
    unchanged = sheet is image
    size = sheet.width * points, sheet.height * points
    if black and unchanged and is_two_tone(image):
        sheet = image.convert("L").point(lambda v: 255 if v > 127 else 0, "1")
    elif black:
        sheet = flatten(sheet)
        if max(sheet.size) < SMALL_PAGE:  # one bit per pixel needs more pixels
            sheet = rescale(sheet, dpi)[0]
        sheet = sheet.point(lambda v: 255 if v > 150 else 0, "1")
    entries, data = encode_picture(sheet, kept if unchanged and not black else None)
    stored = work / "picture"
    stored.write_bytes(data)
    return Page(*size, entries, str(stored), b"\n".join(layers)), sheets


# Documents


def page_count(pdf):
    for line in run("pdfinfo", pdf).decode(errors="replace").splitlines():
        if line.startswith("Pages:"):
            return int(line.split()[1])
    raise RuntimeError(_("cannot read the page count of {}").format(pdf))


def documents(inputs):
    """Group inputs into (output stem, [sources]): one per PDF, one per set of images."""
    docs, loose = [], []
    for item in map(Path, inputs):
        if item.is_dir():
            files = sorted(item.iterdir())
            images = [f for f in files if f.suffix.lower() in IMAGE_SUFFIXES]
            if images:
                docs.append((item / item.resolve().name, images))
            docs += [(f.with_suffix(""), [f]) for f in files
                     if f.suffix.lower() == ".pdf" and not f.stem.endswith("_ocr")]
        elif item.suffix.lower() == ".pdf" and item.is_file():
            docs.append((item.with_suffix(""), [item]))
        elif item.suffix.lower() in IMAGE_SUFFIXES and item.is_file():
            loose.append(item)
        else:
            raise SystemExit(_("not a PDF, image or folder: {}").format(item))
    if loose:
        docs.append((loose[0].with_suffix(""), loose))
    return docs


def make_document(stem, sources, options, pool, work):
    jobs = []
    for source in sources:
        if source.suffix.lower() == ".pdf":
            total = page_count(source)
            last = min(options.last or total, total)
            jobs += [(str(source), page) for page in range(options.first, last + 1)]
        else:
            jobs.append((str(source), None))
    if not jobs:
        raise RuntimeError(_("no page to process"))
    # Few pages: the cores left over read the columns of a page side by side
    options.threads = max(1, options.jobs // len(jobs))
    jobs = [(source, page, str(work / f"p{index:05d}"), options)
            for index, (source, page) in enumerate(jobs)]
    futures = [pool.submit(process_page, job) for job in jobs]
    pages, sheets, failures = [], [], []
    for (source, page, *_rest), future in zip(jobs, futures):
        try:
            finished, found = future.result()
            pages.append(finished)
            sheets.extend(found)
        except Exception as error:  # report every bad page, then give up on the file
            where = f"{source}" + (f" page {page}" if page else "")
            failures.append(f"{where}: {error}")
    if failures:
        raise RuntimeError("\n".join(failures))

    folder = Path(options.output) if options.output else stem.parent
    folder.mkdir(parents=True, exist_ok=True)
    pdf = folder / f"{stem.name}_ocr.pdf"
    papers = [on_paper(page, options.paper, options.fill, options.scale) for page in pages]
    write_pdf(pdf, pages, papers)
    print(pdf)
    reduced = sum(scale < 0.99 for _width, _height, scale, *_place in papers)
    if reduced and not options.fill and not options.scale:
        print(_("pages larger than the paper, made smaller: {}").format(reduced), file=sys.stderr)
    cut = sum(min(across, up) < -3 for *_sheet, across, up in papers)
    if cut:
        print(_("pages larger than the paper, edges cut: {}").format(cut), file=sys.stderr)
    if options.txt:
        text = folder / f"{stem.name}_ocr.txt"
        text.write_text(document_text(sheets, options.no_headers, options.page_marks, options.notes),
                        encoding="utf-8")
        print(text)


def parse_arguments():
    parser = argparse.ArgumentParser(description=_("Searchable PDFs from scans."))
    parser.add_argument("inputs", nargs="+", help=_("PDF files, images or folders"))
    parser.add_argument("-l", "--lang", default="fra", help=_("Tesseract language (default: fra)"))
    parser.add_argument("-o", "--output", help=_("output folder (default: next to the input)"))
    parser.add_argument("-t", "--txt", action="store_true", help=_("also write indented text"))
    parser.add_argument("--page-marks", action="store_true",
                        help=_("mark where each page starts in the text"))
    parser.add_argument("--notes", choices=("end", "keep", "drop"), default="end",
                        help=_("footnotes in the text: at the end (default), in place or dropped"))
    parser.add_argument("--no-headers", action="store_true",
                        help=_("leave running heads and feet out of the text"))
    parser.add_argument("-j", "--jobs", type=int, default=max(1, (os.cpu_count() or 2) * 7 // 10),
                        help=_("pages processed at once"))
    parser.add_argument("--dpi", type=int,
                        help=_("resolution, when the scan does not tell (default: 300)"))
    parser.add_argument("--first", type=int, default=1, help=_("first PDF page"))
    parser.add_argument("--last", type=int, help=_("last PDF page"))
    parser.add_argument("--paper", choices=[*PAPERS, "original"], default="a4",
                        help=_("paper of the PDF (default: a4), or the size of each original page"))
    size = parser.add_mutually_exclusive_group()
    size.add_argument("--fill", action="store_true",
                      help=_("make the pages as large as the paper allows (default: real size)"))
    size.add_argument("--scale", type=float, metavar="PERCENT",
                      help=_("size of the pages on the paper, 100 being their real size"))
    color = parser.add_mutually_exclusive_group()
    color.add_argument("--gray", action="store_true", help=_("grayscale pages"))
    color.add_argument("--bw", action="store_true", help=_("black and white pages, smallest"))
    parser.add_argument("--brighten", action="store_true",
                        help=_("white paper and black letters, for dark or yellow pages"))
    parser.add_argument("--no-deskew", action="store_true", help=_("do not straighten pages, nor cut out what surrounds them"))
    parser.add_argument("--clean", action="store_true", help=_("clean pages with unpaper"))
    parser.add_argument("--double", action="store_true",
                        help=_("two book pages per sheet: straighten each side"))
    parser.add_argument("--columns", action="store_true",
                        help=_("pages set in columns: read and select them one after the other"))
    options = parser.parse_args()
    if options.scale is not None and options.scale <= 0:
        parser.error(_("--scale takes a positive number"))
    if options.paper == "original" and (options.fill or options.scale):
        parser.error(_("--fill and --scale need --paper a4 or --paper letter"))
    return options


def check_languages(wanted):
    """Stop early, with the install command, when a language model is missing."""
    installed = run("tesseract", "--list-langs").decode().splitlines()[1:]
    missing = [code for code in wanted.split("+") if code not in installed]
    if not missing:
        return
    # Fraktur is the model of a script: its package has another name
    packages = " ".join("tesseract-ocr-script-frak" if code == "Fraktur" else
                        "tesseract-ocr-" + code.lower().replace("_", "-") for code in missing)
    raise SystemExit("\n".join((
        _("missing Tesseract language: {}").format(", ".join(missing)),
        _("install it with: {}").format(f"sudo apt install {packages}"),
        _("installed languages: {}").format(", ".join(l for l in installed if l != "osd")))))


def main():
    options = parse_arguments()
    needed = ["tesseract", "pdftoppm", "pdfinfo", "pdfimages"] + ["unpaper"] * options.clean
    missing = [program for program in needed if not shutil.which(program)]
    if missing:
        raise SystemExit(_("missing programs: {}").format(", ".join(missing)))
    check_languages(options.lang)
    # One thread per process: the pool already fills the cores
    os.environ["OMP_THREAD_LIMIT"] = "1"
    failed = False
    with ProcessPoolExecutor(max_workers=max(1, options.jobs)) as pool:
        for stem, sources in documents(options.inputs):
            with tempfile.TemporaryDirectory(prefix="sandwich-") as work:
                try:
                    make_document(stem, sources, options, pool, Path(work))
                except RuntimeError as error:
                    print(error, file=sys.stderr)
                    failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
