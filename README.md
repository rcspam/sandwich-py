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

`python3 sandwich.py --help` lists the options. Two optional programs: `unpaper`
for `--clean`, and `jbig2` for smaller black and white pages.

## Examples

The commands that name a page of `samples/` can be pasted as they are from the
project folder. Results go to `out/`. Times are from a laptop with 20 threads.

### Everyday

**A scanned PDF.** You get a copy you can search and copy from. The original is
never touched.

```bash
python3 sandwich.py scan.pdf
```

**A folder of page images, as one book.** Ten pages, 2 seconds. The images are
taken in name order and become one PDF and one text, both named after the folder.
In the text, sentences run on from page to page and the footnotes wait at the
end, each under its page number.

```bash
python3 sandwich.py -t -o out samples/fables
```

**Text to read or to feed to another program.** Without the running heads, page
numbers and footnotes.

```bash
python3 sandwich.py -t --no-headers --notes drop -o out samples/fables
```

**Text to quote from.** A mark shows where each page starts.

```bash
python3 sandwich.py -t --page-marks -o out samples/fables
```

**Another language.** The default is French. Give the Tesseract code, or several
joined with `+` for a page that mixes them. If one is missing, the script stops
and names the package to install.

```bash
python3 sandwich.py -t -l eng -o out samples/alice.jpg
```

**A small file to send.** Black and white takes these ten pages from 3.8 MB to
0.27 MB. Keep the default if the pictures or the paper matter to you.

```bash
python3 sandwich.py --bw -o out samples/fables
```

**Part of a PDF.** Handy to try the options on a few pages before a whole book.

```bash
python3 sandwich.py -t --first 10 --last 25 -o out scan.pdf
```

**A folder of PDFs.** Each one gets its own result. Files that end in `_ocr.pdf`
are skipped, so you can run it again later on the same folder.

```bash
python3 sandwich.py -t scans/
```

### Difficult pages

**Crooked, sideways or upside down.** Nothing to ask for. This page leans by 17
degrees and comes out straight, with 99.6 % of its letters right.

```bash
python3 sandwich.py -t -o out samples/hard/crooked.jpg
```

**A photo of a page**, with a shadow, blur and a slanted view: 97.5 %. The
lighting is evened out for reading only, your picture keeps its look.

```bash
python3 sandwich.py -t -o out samples/hard/photo.jpg
```

**A tiny black and white scan**, 574 pixels wide: 96.2 %. It is enlarged before
reading. If you can scan again at 300 dpi, do, it beats any trick.

```bash
python3 sandwich.py -t -l eng -o out samples/hard/small.png
```

**Two book pages on one scan.** `--double` cuts at the binding and straightens
each side by its own angle. The PDF still shows them side by side, the text gives
them one after the other.

```bash
python3 sandwich.py -t --double -o out samples/hard/two-pages.png
```

**Three columns of tiny type**, as in this dictionary: 96 %. With `--columns`,
each column is read apart, and the mouse selects them one at a time in the PDF.

```bash
python3 sandwich.py -t --columns -o out samples/dictionnaire.jpg
```

**Two pages, two columns each.** The options add up.

```bash
python3 sandwich.py -t --double --columns -o out samples/hard/two-pages-columns.jpg
```

**Everything at once**: the same dictionary page lying on its side, seven degrees
off, three columns. The text is as good as from the straight page, but it takes
13 seconds instead of 3, because the script has to read it badly first to find out
that it is sideways. Turning such pages beforehand is worth it for a whole book.

```bash
python3 sandwich.py -t --columns -o out samples/hard/sideways-columns.jpg
```

**A table of figures** on dark paper, 642 pixels wide. The columns line up, but
check the numbers: about one character in ten is wrong here.

```bash
python3 sandwich.py -t -o out samples/annuaire.jpg
```

```
1864...   1,834   2,058   13,906,500    90,114,995   28.88
1874...   2,422   2,371   18,164,816  4143,260,745   27,04
```

**German in Fraktur type.** The standard German model takes the long s for an f
and gets 93.4 %. The two Fraktur models together reach 98.8 %.

```bash
sudo apt install tesseract-ocr-frk tesseract-ocr-script-frak
```

```bash
python3 sandwich.py -t -l frk+Fraktur -o out samples/allemand.jpg
```

**French printed before 1800.** It has the long s too, in roman type. `Fraktur`
is again the best choice, although the letters are not Fraktur at all. The French
model writes `fon pere` for `son pere`.

```bash
python3 sandwich.py -t -l Fraktur -o out samples/lhospital.jpg
```

| Book | `-l fra` | `-l frm` | `-l Fraktur` |
|---|---|---|---|
| Thevet, 1558 | 86.2 % | 82.6 % | 87.0 % |
| Bodin, 1580 | 91.9 % | 86.0 % | 92.5 % |
| L'Hospital, 1716 | 95.1 % | 93.2 % | 97.9 % |
| Rubens, 1773 | 94.3 % | 91.5 % | 96.8 % |

`frm` is the model for Middle French. It did worst on all four pages.

**A long book.** 300 pages took 42 seconds, and no process used more than 190 MB
of memory. By default the script takes about 70 % of the processor threads. Use
`-j` to leave more of them free.

```bash
python3 sandwich.py -t -j 4 -o out book.pdf
```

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

Changes are scored against 18 passages copied by eye from the test scans. They are
in `tests/references`, with `tests/score.py`. The scans are in `samples/`, except
two whose rights are not clear enough to publish them: the magazine page, and the
two-page scan from the pdfsandwich site.

| Page | Right characters |
|---|---|
| Novel, essay, verse, physics textbook | 98.6 to 99.8 % |
| Magazine page with drawings | 99.6 % |
| German tales in Fraktur, `-l frk+Fraktur` | 98.8 % |
| Photo of a page, warped and shadowed | 97.5 % |
| French books of the 18th century, `-l Fraktur` | 97 to 98 % |
| French books of the 16th century, `-l Fraktur` | 87 to 93 % |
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
- The long s is written as a plain s, so that searches find the words.
- `--columns` has to be asked for. It changed nothing on the six pages without
  columns it was tried on.
- Selection was checked in Okular and Firefox, not in Chromium.
- Any text layer already in the PDF is replaced by the new one.
- A graphics card does not help. Tesseract reads on the processor, and that is 55 to
  75 % of the time spent on a page.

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

With the samples, for instance:

```bash
python3 tests/score.py tests/references/lhospital.txt out/lhospital_ocr.txt
```

## Licence

GPL 3, see `LICENSE`. The pages in `samples/` are in the public domain, their
sources are in [samples/README.md](samples/README.md). The script embeds the 572-byte blank font that Tesseract
uses in its own PDFs (`pdf.ttf`, Apache 2.0).
