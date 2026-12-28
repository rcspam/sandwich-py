"""Tests for sandwich.py: python3 -m unittest discover -s tests"""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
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

    def test_stain_in_the_margin_is_left_out(self):
        def text(first, confidence):
            stained = [sandwich.Word(first, 0, 10, confidence), *words(("told", 200, 240))]
            lines = [line(words(("once", 200, 240)), y=y) for y in (0, 40, 80)] + [line(stained, y=120)]
            return sandwich.drop_noise(lines)[-1].words[0].text
        self.assertEqual(text("E", 40), "told")
        self.assertEqual(text("4", 95), "4")  # a verse number
        self.assertEqual(text("Note", 40), "Note")

    def test_line_cut_at_a_wide_blank_is_joined(self):
        # A page photographed at an angle: the lines rise by 5 % to the right
        def piece(text, left, right, y, block):
            return line(words((text, left, right)), y=y, block=block)._replace(base=y + 30, slope=-0.05)
        pieces = [piece("one", 0, 400, 0, "a"), piece("three.", 260, 400, 38, "a"), piece("two", 0, 200, 40, "b"),
                  piece("four", 0, 400, 80, "b"), piece("five", 0, 400, 120, "b"), piece("six", 0, 400, 160, "b"),
                  piece("seven", 0, 400, 200, "c"), piece("title", 100, 300, 240, "d")]
        pieces[1] = pieces[1]._replace(base=70)
        joined = sandwich.mend_rows(pieces)
        self.assertEqual([[w.text for w in row.words] for row in joined],
                         [["one"], ["two", "three."], ["four"], ["five"], ["six"], ["seven"], ["title"]])
        self.assertEqual(len({row.block for row in joined[:6]}), 1)
        self.assertNotEqual(joined[6].block, joined[5].block)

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

    def test_pages_are_put_on_paper(self):
        page = Image.new("RGB", (800, 1500), "white")
        ImageDraw.Draw(page).text((100, 200), LEFT[0], "black", ImageFont.truetype(FONT, 40))
        for angle, options, expected in ((0, (), (595, 842)), (90, (), (842, 595)),
                                         (0, ("--paper", "letter", "--fill"), (612, 792))):
            text, *size = self.read(page.rotate(angle, expand=True), "--no-deskew", *options)
            for found, wanted in zip(size, expected):
                self.assertAlmostEqual(found, wanted, delta=1)

    def test_size_of_a_page_on_its_paper(self):
        small, large = (sandwich.Page(*size, "", "", b"") for size in ((300, 500), (900, 1584)))
        self.assertEqual(sandwich.on_paper(small, "original"), (300, 500, 1, 0, 0))
        self.assertEqual(sandwich.on_paper(small, "letter"), (612, 792, 1, 156, 146))
        self.assertEqual(sandwich.on_paper(small, "letter", scale=80), (612, 792, 0.8, 186, 196))
        self.assertEqual(sandwich.on_paper(large, "letter"), (612, 792, 0.5, 81, 0))  # never cut
        self.assertEqual(sandwich.on_paper(large, "letter", scale=100)[3:], (-144, -396))
        *_sheet, scale, across, up = sandwich.on_paper(small, "letter", fill=True)
        self.assertAlmostEqual(500 * scale, 792)
        self.assertAlmostEqual(2 * across + 300 * scale, 612)

    def test_white_text_on_a_dark_band_is_kept(self):
        page = Image.new("RGB", (1654, 2339), "white")
        draw, font = ImageDraw.Draw(page), ImageFont.truetype(FONT, 28)
        small = ImageFont.truetype(FONT.replace("Serif", "Sans"), 18)
        for index, text in enumerate(LEFT):
            draw.text((200, 200 + 40 * index), f"{text} {RIGHT[index]}", "black", font)
        draw.rectangle((0, 2050, 1654, 2186), "#1d3f72")
        for index in range(5):
            draw.text((200, 2058 + 24 * index), f"{RIGHT[index]} {LEFT[index]}", "white", small)
        text, *_size = self.read(page, "--dpi", "200")
        self.assertIn("quick brown fox jumps Seven ships", text)
        for index in range(5):
            self.assertIn(f"{RIGHT[index]} {LEFT[index]}", text)

    def test_only_true_rules_are_erased(self):
        page = Image.new("L", (1200, 900), 255)
        draw = ImageDraw.Draw(page)
        draw.line((100, 200, 1100, 200), 0, 4)  # a rule, then a stroke through bold letters
        for x in range(100, 1100, 20):
            draw.rectangle((x, 380, x + 10, 420), 0)
        draw.line((100, 400, 1100, 400), 0, 4)
        left = np.asarray(sandwich.erase_rules(page))
        self.assertEqual(left[190:210].min(), 255)
        self.assertEqual(left[400, 100:1100].max(), 0)

    def test_dark_page_is_brightened(self):
        page = Image.new("RGB", (900, 1200), (120, 100, 70))
        draw = ImageDraw.Draw(page)
        draw.rectangle((100, 100, 800, 110), fill=(20, 15, 10))  # ink
        draw.rectangle((100, 700, 180, 780), fill=(110, 20, 20))  # a red stamp
        page.paste(page.crop((450, 0, 900, 1200)).point(lambda v: v // 2), (450, 0))  # shadow
        done = sandwich.brighten(page)
        self.assertGreater(min(done.getpixel((200, 400))), 245)
        self.assertGreater(min(done.getpixel((700, 400))), 245)
        self.assertLess(max(done.getpixel((200, 105))), 80)
        red, green, blue = done.getpixel((140, 740))
        self.assertGreater(red, 3 * green)

    def test_photo_of_a_page_is_laid_flat(self):
        sheet = Image.new("RGB", (900, 1200), (235, 230, 215))
        draw = ImageDraw.Draw(sheet)
        for y in range(150, 1050, 60):
            draw.rectangle((120, y, 780, y + 12), fill=(30, 30, 30))
        corners = [(210, 140), (1010, 90), (1090, 1300), (120, 1240)]
        for table in ((70, 50, 40), (200, 160, 120), (70, 110, 190)):  # dark, light, blue
            photo = Image.new("RGB", (1200, 1450), table)
            system, target = [], []
            for (x, y), (u, v) in zip(corners, ((0, 0), (900, 0), (900, 1200), (0, 1200))):
                system += [(x, y, 1, 0, 0, 0, -u * x, -u * y), (0, 0, 0, x, y, 1, -v * x, -v * y)]
                target += [u, v]
            how = np.linalg.solve(system, target)
            laid = [Image.new("L", sheet.size, 255), sheet]
            mask, shot = (picture.transform(photo.size, Image.PERSPECTIVE, how) for picture in laid)
            photo.paste(shot, mask=mask)
            found = sandwich.find_sheet(photo)
            self.assertLess(np.abs(found - corners).max(), 6, table)
            flat = np.asarray(sandwich.lay_flat(photo, found).convert("L"))
            for edge in (flat[0], flat[-1], flat[:, 0], flat[:, -1]):  # no table left
                self.assertGreater(np.median(edge), 215)
            dark = flat < 90
            full = dark.sum(axis=1) > 0.98 * dark.sum(axis=1).max()
            edges = np.array([np.nonzero(row)[0][[0, -1]] for row in dark[full]])
            self.assertGreater(len(edges), 60)
            self.assertLess(np.ptp(edges, axis=0).max(), 8)  # upright margins

    def test_box_on_a_page_is_not_a_sheet(self):
        page = Image.new("RGB", (1200, 1700), "white")
        draw = ImageDraw.Draw(page)
        draw.rectangle((100, 300, 1100, 1600), fill=(255, 226, 168))
        self.assertIsNotNone(sandwich.find_sheet(page))  # nothing around: a yellow sheet
        draw.text((150, 100), "Some words above the box", "black", ImageFont.truetype(FONT, 44))
        self.assertIsNone(sandwich.find_sheet(page))

    def test_blank_page_is_left_alone(self):
        text, width, height = self.read(Image.new("RGB", (1700, 2550), "white"), "--paper", "original")
        self.assertEqual((text, width, height), ("", 408, 612))


if __name__ == "__main__":
    unittest.main()
