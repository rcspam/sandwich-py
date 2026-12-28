# sandwich-py

Turns scanned pages into PDFs you can search and copy from, and into plain text
that keeps its indentation.

It takes PDFs, images or whole folders. It is one Python script around
[Tesseract](https://github.com/tesseract-ocr/tesseract), with no other OCR
engine and nothing sent over the network.

It started as a rewrite of [pdfsandwich](http://www.tobias-elze.de/pdfsandwich/)
by Tobias Elze: a "sandwich" is a page picture with the recognized text hidden
underneath. The idea is his. The code here is new.

## Quick start

On Debian or Ubuntu:

```bash
sudo apt install tesseract-ocr tesseract-ocr-fra poppler-utils python3-numpy python3-pil
```

```bash
python3 sandwich.py -t scan.pdf
```

This writes `scan_ocr.pdf` and, because of `-t`, `scan_ocr.txt`.

| Need | Command |
|---|---|
| A folder of page images, as one book | `sandwich.py -t folder/` |
| Another language, or two | `-l eng`, `-l fra+deu` (the default is French) |
| Two book pages on each scan | `--double` |
| Pages set in columns | `--columns` |
| Text without running heads and page numbers | `-t --no-headers` |
| Text with a mark at each new page | `-t --page-marks` |
| The smallest PDF | `--bw` |

`sandwich.py --help` lists the rest. If a language is missing, the script says
which package to install. Two optional programs: `unpaper` for `--clean`, and
`jbig2` for smaller black and white pages.

## Why another one

I wanted three things together: text whose paragraphs, verses and tables stay
where they are on the page, scans straightened whatever their angle, and a tool
as light as pdfsandwich. OCRmyPDF makes excellent PDFs, but its text output
does not keep the indentation.

## How it works

### Two copies of each page

What Tesseract reads best and what a person wants to look at are two different
pictures. So each page is split in two from the start.

The reading copy is turned to grey and reworked freely:

1. The paper is evened out. Its shade is measured on a small copy where the ink
   has been wiped off, then divided out. Shadows and brown paper disappear.
2. Small scans are enlarged and slightly softened.
3. The page is straightened. The right angle is the one that makes the rows of
   ink most sharply separated from the blank rows.
4. Ruled lines are erased, because they read as stray `|` and `l`.

The page you see stays as close to the scan as possible. A straight JPEG goes
into the PDF byte for byte. A PDF page that holds a single scan has its picture
taken out at its real resolution, unless something was stamped over it.

### Read once, and again only when in doubt

Tesseract says how sure it is of each word. The script uses this to spend time
only where it pays:

- Below 50 % on average, the page may be sideways or upside down. Only then is
  its orientation checked.
- Below 85 %, the page is read twice more, with a local threshold and with
  isolated dots wiped off. The reading with the most certain letters wins.
- Clean pages, the usual case, are read once.

### Columns

With `--columns`, the script looks for the gutters: blank or ruled strips that
run down the page. Each column is read apart. A heading that belongs to one
column stays above it, and a line that runs across the page stays whole.

### Selecting text in the PDF

Knowing the right order is not enough: some viewers work it out again. Okular
cuts between two columns only if the gutter is at least twice as wide as the
average space between words. Poppler joins two blocks closer than 0.7 times the
type size. In a dense dictionary, both get it wrong, and dragging the mouse down
one column copies all three.

So the script writes the hidden text itself. It stretches each word up to the
next one, which leaves narrow and regular spaces, and it trims the ends of lines
that come too close to the next column. The words stay under their picture, and
the gutters become obvious to the viewer.

### The text file

The left margin is fitted as a line, since it often leans a little, and each
indentation is counted from it. Wide gaps are kept, table cells are lined up,
footnotes go to the end of the document, and a sentence runs on from one page to
the next without a break.

## Measured, not guessed

Passages were copied by eye from 13 places in the test scans, and every change was
scored against them. They are in `tests/references`, with `tests/score.py`. The
scans come from archive.org and are not in this repository.

| Page | Right characters |
|---|---|
| Novel, essay, verse, physics textbook | 98.6 to 99.8 % |
| Magazine page with drawings | 99.6 % |
| Photo of a page, warped and shadowed | 97.5 % |
| Dictionary, three columns of tiny type | 96 % |
| Table of figures on dark paper | 91 % |
| Stamp catalogue with dot leaders | 84 % |

Next to pdfsandwich 0.1.7 with `-rgb`, on the same machine (20 threads):

| | pdfsandwich | sandwich-py |
|---|---|---|
| 10 book pages | 5.5 s | 2.1 s |
| Right characters, page 1 of that book | 97.5 % | 99.8 % |
| Two-page scan, left and right page | 98.5 and 97.4 % | 99.7 and 99.2 % |

This is a small set of pages, mostly old French books. Your scans may differ.

Some ideas were tried and dropped because the numbers did not follow:

- A larger English model for Tesseract (23 MB) read no better than the one
  packaged by Ubuntu.
- Tesseract with several threads is slower: 7.9 s with one thread on the whole
  dictionary page, 11.8 s with eight. Pages and columns run side by side instead.
- Enlarging pages of normal size, or voting between three readings, cost much
  more time for next to nothing.
- Erasing drawings before reading did less good than measuring the paper better.

## Limits

- Handwriting and rubber stamps are not read.
- Small capitals and roman numerals in tiny type are often wrong, and
  old-style 1s can come out as 4s in tables.
- With the standard German model, the long s of Fraktur is read as an f.
- `--columns` has to be asked for. It changed nothing on the six pages without
  columns it was tried on.
- Selection was checked in Okular and Firefox, not in Chromium.
- Any text layer already in the PDF is replaced by the new one.

## Tests

```bash
python3 -m unittest discover -s tests
```

They need the English model (`tesseract-ocr-eng`) and the DejaVu fonts. Everything
was tested with Python 3.12, Tesseract 5.3.4 and Poppler 24.02.

To score a page of your own against a passage you typed:

```bash
python3 tests/score.py passage.txt scan_ocr.txt
```

## Licence

GPL 3, see `LICENSE`. The script embeds the 572-byte blank font that Tesseract
uses in its own PDFs (`pdf.ttf`, Apache 2.0).
