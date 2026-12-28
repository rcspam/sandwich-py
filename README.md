<img src="docs/icon.svg" alt="A sandwich with a PDF page inside" width="128">

# sandwich-py

**English** | [Français](README.fr.md)

Turn scans and photos of printed pages into PDFs you can search, and into text
files.

A scan is only a picture. You see words, but the computer does not: you cannot
search them, select them or copy them. This script reads the pages for you and
gives you two files:

- a **PDF** of your pages, with real text hidden behind the picture. It looks like your
  scan, or comes out in black on white if you add `--brighten`;
- a **text file** laid out like the page, with its paragraphs, verses and tables.

Everything happens on your computer. Nothing is sent over the internet, and your
original files are never changed.

## Examples

From left to right: the scan, the PDF, the PDF with `--brighten`, and the text file. The
text is the same with or without `--brighten`. The empty edges around the pages are
cropped in these pictures. The options are explained below.

![A dark photo of an English page, the PDF as is and in black on white, and the text](docs/preview-english.webp)

**English.** A dark photo, taken at an angle. The script finds the page on the table, cuts
it out and makes it a rectangle again. 99 % of the letters are right.

```bash
python3 sandwich.py -t -l eng -o out samples/hard/english-dark.jpg
```

In black on white:

```bash
python3 sandwich.py -t --brighten -l eng -o out samples/hard/english-dark.jpg
```

![A crooked scan of a French page, the PDF as is and in black on white, and the text](docs/preview-french.webp)

**French.** A page of a play, scanned very crooked. The script straightens it on its own.
99.6 % of the letters are right.

```bash
python3 sandwich.py -t -o out samples/hard/crooked.jpg
```

In black on white:

```bash
python3 sandwich.py -t --brighten -o out samples/hard/crooked.jpg
```

![A photo of a German page in Gothic type, the PDF as is and in black on white, and the text](docs/preview-german.webp)

**German.** Gothic type on yellow paper, with a shadow across the page. 99 % of the
letters are right. It needs two more packages, see [Old books](#old-books).

```bash
python3 sandwich.py -t -l frk+Fraktur -o out samples/hard/german-dark.jpg
```

In black on white:

```bash
python3 sandwich.py -t --brighten -l frk+Fraktur -o out samples/hard/german-dark.jpg
```

## Install

You need Linux and a terminal. These commands are for Debian, Ubuntu and their
relatives.

**1. Install the tools it relies on.** Tesseract is the program that recognizes
the letters. The last two packages teach it French and English.

```bash
sudo apt install git poppler-utils python3-numpy python3-pil tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng
```

**2. Download the script**, then go into its folder.

```bash
git clone https://github.com/rcspam/sandwich-py.git
```

```bash
cd sandwich-py
```

**3. Try it on a page that comes with it.**

```bash
python3 sandwich.py -t -o out samples/theatre.jpg
```

It prints the names of the two files it made:

```
out/theatre_ocr.pdf
out/theatre_ocr.txt
```

Open the PDF and select a few words with the mouse. If that works, you are ready.

## Use it on your own pages

```bash
python3 sandwich.py -t -l eng my-scan.pdf
```

Piece by piece:

- `-t` asks for the text file too. Without it, you only get the PDF.
- `-l eng` says the page is in English. **Without `-l`, the script expects
  French.** See [Languages](#languages).
- `my-scan.pdf` is your file. It can be a PDF, a picture (JPEG, PNG, TIFF...) or a
  whole folder.
- `-o out`, as in the first try, puts the results in the folder `out`. Without it,
  they go next to your file, with `_ocr` added to the name.

### What do your pages look like?

Most pages need nothing more. Crooked, dark, sideways and upside-down pages are
sorted out without asking. For the others, add an option:

| Your pages | Add |
|---|---|
| Two book pages on each scan | `--double` |
| Text in columns, like a newspaper or a dictionary | `--columns` |
| Old books with letters like `ſ` | `-l Fraktur`, see [Old books](#old-books) |

| You want | Add |
|---|---|
| White paper and black letters in the PDF, for dark or yellow pages | `--brighten` |
| Keep a photo as it was taken, table included | `--no-deskew` |
| A much smaller PDF, in black and white | `--bw` |
| Pages that fill the A4 sheet | `--fill` |
| US Letter paper instead of A4 | `--paper letter` |
| Text without page numbers and repeated titles | `--no-headers` |
| Text without footnotes | `--notes drop` |
| A mark in the text where each page starts | `--page-marks` |
| Only some pages of a PDF, here 10 to 25 | `--first 10 --last 25` |

You can combine the options. For the full list: `python3 sandwich.py --help`

### The size of the pages

The pages of the PDF are A4 sheets. Your document is in the middle of the sheet, at its
real size. If it is larger than the sheet, it is made smaller and the script tells you.
Wide pages come out in landscape.

**To fill the sheet**, add `--fill`. The document is made as large as possible, without
being stretched or cut.

```bash
python3 sandwich.py --fill -o out samples/theatre.jpg
```

**To choose the scale**, add `--scale` with a percentage: 100 is the real size, 80 is a
bit smaller. If the document no longer fits, its edges are cut and the script tells you.

```bash
python3 sandwich.py --scale 80 -o out samples/theatre.jpg
```

**For US Letter paper**, add `--paper letter`. It works with `--fill` and `--scale` too.

```bash
python3 sandwich.py --paper letter --fill -o out samples/theatre.jpg
```

**For pages without a sheet around them**, cut to the size of your document, add
`--paper original`.

A scan usually tells its resolution, which gives the real size. A photo does not, so the
size is a guess. If it comes out wrong, give the resolution yourself, for example
`--dpi 400`.

## Everyday examples

The pages used here are in the folder `samples`, so you can paste these commands
as they are.

**A folder of pictures, one per page, as a single book.** The pictures are taken
in name order, so number them: `page-01`, `page-02`... Ten pages take about two
seconds.

```bash
python3 sandwich.py -t -o out samples/fables
```

**Text that is pleasant to read**, without page numbers, repeated titles or
footnotes. Sentences run on from one page to the next.

```bash
python3 sandwich.py -t --no-headers --notes drop -o out samples/fables
```

**A small PDF to send by mail.** These ten pages go from 3.8 MB to 0.27 MB. You
lose the colors, so keep the normal PDF for pages with photos.

```bash
python3 sandwich.py --bw -o out samples/fables
```

**A folder full of PDFs.** Each one gets its own result. You can run it again
later: files that end in `_ocr.pdf` are skipped.

```bash
python3 sandwich.py -t scans/
```

## Difficult examples

**A very crooked page.** This one leans by 17 degrees. It comes out straight.

```bash
python3 sandwich.py -t -o out samples/hard/crooked.jpg
```

**A photo of a page**, like one taken with a phone. Keep the whole page in the picture,
with a bit of table all around: the script then finds its four edges, cuts it out and
undoes the slanted view. It works on dark, light or coloured tables, but not on a white
one. Here the bottom edge is missing, so the page is only straightened.

With `--brighten`, the PDF shows black letters on white paper. Without it, the
text is just as good, but the PDF keeps the look of the photo. Large dark pictures
may come out a little paler, so leave it out for a book of photographs.

```bash
python3 sandwich.py -t --brighten -o out samples/hard/photo.jpg
```

**A tiny picture.** It is enlarged before reading. If you still have the book, a
new scan at 300 dpi (dots per inch, a setting of your scanner) will do better.

```bash
python3 sandwich.py -t -l eng -o out samples/hard/small.png
```

**Two book pages on one scan.** Each side is straightened on its own. In the text,
the left page comes first, then the right one.

```bash
python3 sandwich.py -t --double -o out samples/hard/two-pages.png
```

**A dictionary in three columns.** Without `--columns`, the mouse may select all
three columns at once in the PDF. With it, they stay apart.

```bash
python3 sandwich.py -t --columns -o out samples/dictionnaire.jpg
```

**Two pages with two columns each.** Just use both options.

```bash
python3 sandwich.py -t --double --columns -o out samples/hard/two-pages-columns.jpg
```

**The worst case:** the dictionary page lying on its side, and crooked too. The
text is as good as before, but it takes 13 seconds instead of 3: the script first
reads the page the wrong way, then notices. For a whole book like this, turn the
pages beforehand.

```bash
python3 sandwich.py -t --columns -o out samples/hard/sideways-columns.jpg
```

**A table of numbers on dark paper.** The columns line up in the text, but always
check the numbers. On this poor scan, about one character in ten is wrong.

```bash
python3 sandwich.py -t -o out samples/annuaire.jpg
```

**A very long book.** 300 pages took 42 seconds on a laptop with a 20-thread
processor. The script uses most of the processor. To keep some of it for
yourself, limit the number of pages read at the same time:

```bash
python3 sandwich.py -t -j 4 -o out samples/fables
```

## Languages

Tesseract needs to know the language to guess the words well. Each language has a
short code and a package to install:

| Language | Option | Package |
|---|---|---|
| French | nothing, or `-l fra` | `tesseract-ocr-fra` |
| English | `-l eng` | `tesseract-ocr-eng` |
| German | `-l deu` | `tesseract-ocr-deu` |
| Spanish | `-l spa` | `tesseract-ocr-spa` |

There are more than a hundred. If you ask for one you do not have, the script
stops and tells you what to install. For a page in two languages, join the codes:
`-l fra+eng`.

### Old books

Old printers used a second letter s, the long s: `ſ`. It looks so much like an f
that the usual models get it wrong, and `son` becomes `fon`. The `Fraktur` models
know this letter. In the result it is written as a normal s, so that you can
search for the words.

```bash
sudo apt install tesseract-ocr-frk tesseract-ocr-script-frak
```

**German in Gothic type (Fraktur).** Use both models together. They get 98.8 % of
the letters right on this page, against 93.4 % for modern German.

```bash
python3 sandwich.py -t -l frk+Fraktur -o out samples/allemand.jpg
```

**French printed before about 1800.** Use `Fraktur` alone. These books are not in
Gothic type, but it still reads them best:

```bash
python3 sandwich.py -t -l Fraktur -o out samples/lhospital.jpg
```

| Letters read correctly | `fra` | `frm` | `fra+Fraktur` | `Fraktur` |
|---|---|---|---|---|
| Thevet, 1558 | 85.1 % | 81.3 % | 84.4 % | **88.5 %** |
| Bodin, 1580 | 91.9 % | 86.0 % | 92.3 % | **92.5 %** |
| L'Hospital, 1716 | 95.1 % | 93.2 % | 97.0 % | **97.9 %** |
| Rubens, 1773 | 94.3 % | 91.5 % | 95.6 % | **96.8 %** |

`frm` is the model for French from 1400 to 1600. Despite its name, it did worse
here than plain French. For books printed after 1800, plain French is enough.

## How good is it?

No program reads without mistakes. To get an idea, 98 % means about one wrong
letter per line. Here is what to expect:

| Page | Letters read correctly |
|---|---|
| Clean book page | 98.6 to 99.8 % |
| Dark or shadowed photo | 97.5 to 99 % |
| French book of the 1700s | 97 to 98 % |
| Tiny picture | 96 % |
| Dictionary in very small type | 96 % |
| French book of the 1500s | 88 to 93 % |
| Table of numbers on dark paper | 92 % |
| Catalogue full of drawings and dots | 84 % |

These figures come from passages typed by eye and compared letter by letter. There
are few of them, mostly from old French books, so yours may differ.

What it does not do:

- read handwriting and rubber stamps;
- flatten a page that curves near the spine of a book;
- guess that a page has columns: you have to say `--columns`;
- keep the text a PDF already had: it is replaced by the new one.

Small capitals and Roman numerals in tiny type are often wrong. A more powerful
graphics card changes nothing, the work is done by the processor.

## How it works

1. **A working copy.** Each page is copied. On the copy, shadows and yellow paper
   are wiped out, small letters are enlarged, and the lines around tables are
   erased. The page you will see in the PDF is only touched up
   if you ask, with `--brighten` or `--bw`.
2. **Straightening.** On a photo, the page is first cut out of the table and made a
   rectangle. Then the script tries small turns until the lines of text are level, and
   turns both the copy and your page.
3. **Reading.** Tesseract reads the copy and says how sure it is of each word. If
   it is not sure, the script checks whether the page is sideways, or tries again
   with other settings, and keeps the best reading. Letters and invoices on plain white
   paper are read twice, once from the copy and once from your page as it is.
4. **The PDF.** Your page goes in as a picture, and the words are placed behind it,
   invisible, each at its own spot. That is the "sandwich".
5. **The text file.** The position of each word tells where paragraphs start, how
   far verses are indented and where the columns of a table are.

The details, the measurements and the ideas that failed are in
[docs/how-it-works.md](docs/how-it-works.md).

## Where it comes from

The idea and the name come from [pdfsandwich](http://www.tobias-elze.de/pdfsandwich/)
by Tobias Elze. The code here is new. I wanted text files that keep the layout of
the page, and a tool that stays small and fast.
[OCRmyPDF](https://github.com/ocrmypdf/OCRmyPDF) is a larger and more complete
program for searchable PDFs. Look at it if you do not need the laid-out text.

## For developers

One Python file, `sandwich.py`, tested with Python 3.12, Tesseract 5.3.4 and
Poppler 24.02. Two optional programs: `unpaper` for the option `--clean`, and
`jbig2` for smaller black and white PDFs.

The tests draw their own pages, then check that the script reads them back. For that
they need the English model and the DejaVu font (`fonts-dejavu-core`, already there on
most systems). The script itself does not use the font.

```bash
python3 -m unittest discover -s tests
```

To measure a result against a passage you typed yourself:

```bash
python3 tests/score.py tests/references/lhospital.txt out/lhospital_ocr.txt
```

## Licence

GPL 3, see [LICENSE](LICENSE). The pages in `samples` are in the public domain,
their sources are in [samples/README.md](samples/README.md). The script contains
the 572-byte blank font that Tesseract uses in its own PDFs (`pdf.ttf`, Apache
2.0).
