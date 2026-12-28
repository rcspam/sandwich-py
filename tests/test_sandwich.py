"""Tests for sandwich.py: python3 -m unittest discover -s tests"""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).resolve().parent.parent / "sandwich.py"
sys.path.insert(0, str(SCRIPT.parent))
import sandwich  # noqa: E402

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
LEFT = ("The quick brown fox jumps", "over the lazy dog and runs", "through the quiet garden",
        "until the evening comes") * 9
RIGHT = ("Seven ships sailed northward", "with copper and fresh water", "while the captain counted",
         "every single lantern") * 9


def two_columns(gutter):
    """A page of two columns with a heading over each and a page number."""
    page = Image.new("RGB", (1700, 2400), "white")
    draw, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 40)
    start = 150
    second = start + int(max(draw.textlength(text, font) for text in LEFT)) + gutter
    for x, heading, lines in ((start, "ALPHA", LEFT), (second, "BETA", RIGHT)):
        draw.text((x + 200, 110), heading, "black", font)
        for index, text in enumerate(lines):
            draw.text((x, 260 + 54 * index), text, "black", font)
    draw.text((second + 560, 110), "57", "black", font)
    return page


def words(*texts):
    """Words laid out from (text, left, right) triples."""
    return [sandwich.Word(text, left, right, 95) for text, left, right in texts]


def line(entries, y=0, kind="", block="a", size=10):
    return sandwich.Line(entries[0].left, y, block, " ".join(w.text for w in entries), size, kind,
                         entries, y + 30, 0.0, 30.0, False)


class Columns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        source = Path(cls.folder.name) / "page.png"
        two_columns(gutter=24).save(source)  # half as wide as the type is high
        subprocess.run([sys.executable, "-B", str(SCRIPT), "-l", "eng", "-t", "--columns", str(source)],
                       check=True, capture_output=True)
        cls.pdf = source.with_name("page_ocr.pdf")
        cls.text = source.with_name("page_ocr.txt").read_text()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_each_heading_stands_over_its_column(self):
        found = [self.text.index(mark) for mark in ("ALPHA", "quick brown", "BETA", "Seven ships")]
        self.assertEqual(found, sorted(found))
        self.assertRegex(self.text, r"BETA +57")

    def test_viewers_keep_the_columns_apart(self):
        # Okular cuts between two columns when the gutter is at least twice as
        # wide as the spaces between words, Poppler at 0.7 times the type size
        layout = subprocess.run(["pdftotext", "-bbox", str(self.pdf), "-"],
                                capture_output=True, text=True, check=True).stdout
        found = [(text, *map(float, box)) for *box, text in re.findall(
            r'xMin="(\S+)" yMin="(\S+)" xMax="(\S+)" yMax="(\S+)">([^<]+)<', layout)]
        box = {text: (left, right, bottom - top) for text, left, top, right, bottom in found}
        gutter = box["Seven"][0] - box["runs"][1]
        space = box["lazy"][0] - box["the"][1] if box["the"][1] < box["lazy"][0] else 0
        space = max(space, box["dog"][0] - box["lazy"][1])
        self.assertGreaterEqual(gutter, 2 * space)
        self.assertGreaterEqual(gutter, 0.7 * box["runs"][2])

    def test_pdf_is_sound(self):
        report = subprocess.run(["pdfinfo", str(self.pdf)], capture_output=True, text=True)
        self.assertEqual((report.returncode, report.stderr), (0, ""))
        self.assertIn("Pages:           1", report.stdout)


class Text(unittest.TestCase):
    def test_table_cells_line_up(self):
        rows = [line(words(("1850", 0, 40), (first, 100 - 10 * len(first), 100), ("7", 290, 300)), y)
                for y, first in ((0, "82"), (40, "1,020"), (80, "3"))]
        texts = [row.text for row in sandwich.set_text(rows, 10)]
        self.assertEqual({len(text) for text in texts}, {30})

    def test_wide_gap_is_kept_on_a_single_line(self):
        head = line(words(("XX", 0, 20), ("TITLE", 220, 270)))
        self.assertEqual(sandwich.set_text([head], 10)[0].text, "XX" + " " * 20 + "TITLE")

    def test_drawings_leave_no_letters(self):
        noise = [sandwich.Word(t, 10 * i, 10 * i + 8, c) for i, (t, c) in
                 enumerate((("15.", 96), ("SR", 19), ("es", 9), ("Nb", 7), ("ne", 0), ("ei", 9)))]
        kept = sandwich.drop_noise([line(noise), line(noise[1:])])
        self.assertEqual([[w.text for w in found.words] for found in kept], [["15."]])

    def test_headings_can_be_left_out_of_columns(self):
        body = [line(words(("text", 0, 40)), 100 + 40 * n, "column") for n in range(5)]
        page = [line(words(("ATT", 0, 30)), 0, "head", "h")] + body + [
            line(words(("ATT", 0, 30), ("233", 90, 120)), 340, "head", "i")] + body
        self.assertNotIn("ATT", sandwich.document_text([(page, 10)], True, False, "keep"))
        self.assertEqual(sandwich.document_text([(page, 10)], False, False, "keep").count("ATT"), 2)

    def test_apostrophes_and_ligatures_can_be_searched(self):
        self.assertEqual(sandwich.tidy("l’efﬁcace"), "l'efficace")

    def test_long_s_can_be_searched(self):
        self.assertEqual(sandwich.tidy("ſchloß"), "schloß")


class Pages(unittest.TestCase):
    def read(self, image, *options):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "page.png"
            image.save(source)
            subprocess.run([sys.executable, "-B", str(SCRIPT), "-l", "eng", "-t", *options, str(source)],
                           check=True, capture_output=True)
            size = subprocess.run(["pdfinfo", str(source.with_name("page_ocr.pdf"))],
                                  capture_output=True, text=True).stdout
            width, height = map(float, re.search(r"Page size:\s+([\d.]+) x ([\d.]+)", size).groups())
            return source.with_name("page_ocr.txt").read_text(), width, height

    def test_page_in_any_position(self):
        page = Image.new("RGB", (1700, 2400), "white")
        draw, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 44)
        for index, text in enumerate(LEFT):
            draw.text((200, 200 + 56 * index), f"{text} {RIGHT[index]}", "black", font)
        for angle in (90, 180, 270, 12):
            with self.subTest(angle=angle):
                text, width, height = self.read(page.rotate(angle, expand=True, fillcolor="white"))
                self.assertIn("quick brown fox jumps Seven ships", text)
                self.assertLess(width, height)

    def test_blank_page_is_left_alone(self):
        text, width, height = self.read(Image.new("RGB", (1700, 2550), "white"))
        self.assertEqual((text, width, height), ("", 408, 612))


if __name__ == "__main__":
    unittest.main()
