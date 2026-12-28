#!/usr/bin/env python3
"""Share of right characters: score.py reference.txt output_ocr.txt [...]

The reference may be a passage of the page only: it is looked for in the output.
"""

import re
import sys

import numpy as np


def plain(text):
    """Leave out what is a matter of taste: quotes, dashes and spacing."""
    for old, new in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("''", '"'), ("″", '"'),
                     ("–", "—"), ("…", "..."), ("º", "°")):
        text = text.replace(old, new)
    return re.sub(r" ([;:!?»,])", r"\1", re.sub(r"\s+", " ", text)).strip()


def score(reference, output):
    wanted, found = (np.array([ord(c) for c in plain(text)]) for text in (reference, output))
    if not found.size:
        return 0.0
    costs, steps = np.zeros(len(found) + 1), np.arange(len(found) + 1)
    for count, char in enumerate(wanted, 1):
        fresh = np.minimum(costs + 1, np.concatenate(([count], costs[:-1] + (found != char))))
        costs = np.minimum.accumulate(fresh - steps) + steps
    return 100 * max(0, 1 - costs.min() / len(wanted))


if __name__ == "__main__":
    reference = open(sys.argv[1], encoding="utf-8").read()
    for path in sys.argv[2:]:
        print(f"{score(reference, open(path, encoding='utf-8').read()):5.1f} %  {path}")
