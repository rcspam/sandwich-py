# How it works, in detail

The short version is in the [README](../README.md). This page is for people who want
to know why it was done this way.

## Two copies of each page

What Tesseract reads best and what a person wants to look at are two different
pictures. So each page is split in two from the start.

The reading copy is turned to grey and reworked freely:

1. The paper is evened out. Its shade is measured on a small copy where the ink
   has been wiped off, then divided out. Shadows and brown paper disappear.
2. Small scans are enlarged and slightly softened.
3. The page is straightened. The right angle is the one that makes the rows of
   ink most sharply separated from the blank rows.
4. Ruled lines are erased, because they read as stray `|` and `l`. A line with ink along
   both sides is left alone: it runs through bold letters or a dark band.

Tesseract is told the resolution of this copy, when the scan gives it. With a wrong
one, it mixes up the columns and cells of a form.

The page you see stays as close to the scan as possible, unless `--brighten` or `--bw`
is asked for. A straight JPEG goes
into the PDF byte for byte. A PDF page that holds a single scan has its picture
taken out at its real resolution, unless something was stamped over it.

## Read once, and again only when in doubt

Tesseract says how sure it is of each word. The script uses this to spend time
only where it pays:

- Below 50 % on average, the page may be sideways or upside down. Only then is
  its orientation checked.
- Below 85 %, the page is read twice more, with a local threshold and with
  isolated dots wiped off. The reading with the most certain letters wins.
- A page with the same white all over, such as a letter or an invoice, is read a second
  time with no preparation at all. White text on a coloured band can get lost in the
  reading copy. The second reading is kept if it is clearly better.
- Other pages, such as most book scans, are read once.

## Columns

With `--columns`, the script looks for the gutters: blank or ruled strips that
run down the page. Each column is read apart. A heading that belongs to one
column stays above it, and a line that runs across the page stays whole.

## Selecting text in the PDF

Knowing the right order is not enough: some viewers work it out again. Okular
cuts between two columns only if the gutter is at least twice as wide as the
average space between words. Poppler joins two blocks closer than 0.7 times the
type size. In a dense dictionary, both get it wrong, and dragging the mouse down
one column copies all three.

So the script writes the hidden text itself. It stretches each word up to the
next one, which leaves narrow and regular spaces, and it trims the ends of lines
that come too close to the next column. The words stay under their picture, and
the gutters become obvious to the viewer.

## Photos of a page

The four edges of the sheet are looked for on a tiny copy, as the straight lines where the
colours change the most, always in the same way. Each line is then placed to within a few
pixels on a larger copy. Working on the ratio between both sides, and not on the light
itself, makes it immune to shadows. The page is then stretched back into a rectangle, and
everything around it is gone.

Nothing is cut unless all four edges are found, clear over at least 80 % of their visible
length, around at least 30 % of the picture. If there is print outside, it was only a box
on the page, and it is left alone too. No flat scan of the samples is touched, except the
almanac page, which lies on a blank canvas.

This was tried on 18 made-up photos: two pages on nine tables. The page was found on 14,
within 6 pixels of its true corners on pictures of 1500 by 2150. White tables and checked
tablecloths defeat it, and the page is then only straightened. The usual recipe with
OpenCV (Canny edges, then a contour with four corners) found 8, and also cut three trap
pages with a large box on them.

The grain of a photo taken in the dark is smoothed before reading. On those photos the
score went from 98.6 to 99.1 % for the English page, and did not move for the German one.

When the page cannot be cut out, its lines are not quite parallel, and Tesseract may cut a
line at the blank between two sentences, then put its end above its start. Two pieces whose
baselines meet in the middle of the blank are joined again. So are blocks that follow each
other at the usual line spacing, on the same margin. On the dark English sample this alone
took the score from 92.2 to 98.9 %.

Stains in the margin are read as letters. A doubtful sign or two, alone to the left of a
line that starts where its neighbours do, is left out.

## White paper, black ink

`--brighten` measures the light on a small copy where ink and small pictures are filled
in, and divides the page by it. The tint of the paper is measured once for the whole
page: measured on the spot, it turned orange drawings blue. The light is never taken to
be less than about a third of that of the best lit paper, or large black drawings would
turn white like shadows. The heart of the letters is then brought to black. Large dark
pictures hold deeper blacks than letters do, and so keep most of their shades.

## The text file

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
| French books of the 16th century, `-l Fraktur` | 88 to 93 % |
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

Everyday documents were tried too: 10 PDF pages with known text, printed to pictures at
200 dpi, slightly tilted and with some noise. They are private, so not in `samples/`.
OCRmyPDF was run with the settings of Paperless-ngx.

| | Words found |
|---|---|
| sandwich-py | 96.3 % |
| OCRmyPDF 17.12 | 95.9 % |

Some ideas were tried and dropped because the numbers did not follow:

- A larger English model for Tesseract (23 MB) read no better than the one
  packaged by Ubuntu.
- Tesseract with several threads is slower: 7.9 s with one thread on the whole
  dictionary page, 11.8 s with eight. Pages and columns run side by side instead.
- Enlarging pages of normal size, or voting between three readings, cost much
  more time for next to nothing.
- Erasing drawings before reading did less good than measuring the paper better.
- The Middle French model (`frm`) reads French books of the 16th to 18th centuries
  worse than the plain French one.
- Joining `fra` and `Fraktur` is worse than `Fraktur` alone on these books. For each
  word Tesseract keeps the reading it is most sure of, and the French model can be
  sure of a wrong f.

A graphics card would not help: Tesseract reads on the processor, and that is 55 to
75 % of the time spent on a page.

Selection in the PDF was checked in Okular and Firefox, not in Chromium.
