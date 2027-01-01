"""bjj-prepare: turn the official IBJJF Rules Book PDF into IBJJF_RULES.txt.

The rulebook is IBJJF's property and is not distributed with this repository. Each
user downloads the official PDF and runs this extractor locally; the output is the
plain-text file that `chunking.chunk_rules` parses.

Pipeline (every stage after the first is a pure function, testable without a PDF):

1. `read_pdf`      PDF -> characters with positions (pdfminer.six, no layout analysis)
2. `build_lines`   characters -> visual lines, grouped by vertical overlap; spaces come
                   from horizontal gaps, and wide gaps split a line into segments
                   (table cells, side-by-side figure labels)
   `reattach_rule_numbers` moves a rule number that a page break separated from its
                   heading back in front of that heading
3. `build_blocks`  lines -> blocks, split where the vertical gap between lines is large
4. `normalize`     blocks -> output lines: rejoin wrapped lines, undo line-end
                   hyphenation, keep table rows one per line, put each rule number on
                   the same line as its text

The PDF must be one of the supported `EDITIONS`; the first output line names which one.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

# Same location as app.RULES_PATH (not imported: app pulls in the reranker and torch).
RULES_PATH = Path(__file__).resolve().parents[2] / "IBJJF_RULES.txt"

# --- edition check ------------------------------------------------------------------


@dataclass(frozen=True)
class Edition:
    """A supported rulebook edition and the lines that must all be printed in its PDF."""

    name: str
    markers: tuple[str, ...]


# v7.0 is the current edition. v6.1 stays supported because the published evaluation
# and the golden set were built against it. In both PDFs the markers are the cover date,
# the back-cover date, the footer of every page and the back-cover version (which for
# the June 2024 file really is "6.2"). All are required, so a re-issue that changes any
# of them is rejected.
EDITIONS: tuple[Edition, ...] = (
    Edition(
        name="IBJJF Rules Book, June 2024 (version 6.1)",
        markers=(
            "JUN.2024",
            "JUNE 2024",
            "VERSION 6.1 2024©ALL RIGHTS RESERVED",
            "VERSION 6.2",
        ),
    ),
    Edition(
        name="IBJJF Rules Book, November 2026 (version 7.0)",
        markers=(
            "NOV 2026",
            "NOVEMBER 2026",
            "VERSION 7.0 2026©ALL RIGHTS RESERVED",
            "VERSION 7.0",
        ),
    ),
)
DOWNLOAD_URL = "https://ibjjf.com/books-videos"


class PrepareError(Exception):
    """Any condition that stops bjj-prepare before it writes output."""


class EditionError(PrepareError):
    """The PDF is readable but is not a supported edition of the rulebook."""


def check_edition(text: str) -> Edition:
    """Return the one edition whose markers all appear in the text; else EditionError.

    Markers must match whole lines: "VERSION 7.0" (back cover) is also the start of the
    v7.0 page footer, so a substring match could not tell that the back cover is missing.
    """
    lines = set(text.splitlines())
    matches = [e for e in EDITIONS if lines.issuperset(e.markers)]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise EditionError(
            "this PDF carries the markers of more than one edition: "
            f"{'; '.join(e.name for e in matches)}."
        )
    missing = "\n".join(
        f"  {e.name}: {', '.join(repr(m) for m in e.markers if m not in lines)}" for e in EDITIONS
    )
    found = sorted(set(re.findall(r"VERSION \d+(?:\.\d+)*", text)))
    raise EditionError(
        "this PDF is not a supported edition of the IBJJF Rules Book.\n"
        f"Missing edition markers, by supported edition:\n{missing}\n"
        f"Version strings found in the PDF: {', '.join(found) or 'none'}.\n"
        f"Download a supported edition (English) from {DOWNLOAD_URL}."
    )


def edition_header(edition: Edition) -> str:
    """First line of the output. It precedes every section, so chunk_rules skips it."""
    return f"Edition: {edition.name}\n"


# --- characters -> lines ------------------------------------------------------------


@dataclass(frozen=True)
class Char:
    text: str
    x0: float
    x1: float
    y0: float  # bottom (PDF coordinates: y grows upwards)
    y1: float  # top
    size: float


@dataclass(frozen=True)
class Segment:
    text: str
    x0: float
    x1: float


@dataclass(frozen=True)
class Line:
    segments: tuple[Segment, ...]
    top: float
    bottom: float
    size: float  # largest font size on the line

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.segments)

    @property
    def x0(self) -> float:
        return self.segments[0].x0

    @property
    def is_row(self) -> bool:
        """Several segments side by side: a table row or a row of figure labels."""
        return len(self.segments) > 1


# Characters below this height on the page are the running footer (IBJJF credit lines
# and the page number); they are dropped from the body text.
FOOTER_TOP = 38.0
# Two characters are on the same line when their vertical extents overlap by at least
# this fraction of the smaller one.
SAME_LINE_OVERLAP = 0.5
# Horizontal gap, as a fraction of the larger font size, that makes a word space ...
SPACE_GAP = 0.15
# ... and that separates two segments (table columns, side-by-side labels). Rule
# numbers sit about 1 font size away from their text, so they stay in one segment.
# Text in a different font size (a label beside a paragraph) splits at a narrower gap.
SEGMENT_GAP = 2.0
SIZE_CHANGE = 1.2
# Lines whose bottoms are further apart than this multiple of the font size start a
# new block (body text: 12pt pitch inside a paragraph, 24pt between paragraphs).
BLOCK_GAP = 1.6
# Horizontal tolerance when matching a line's start to a column of the line above.
COLUMN_TOLERANCE = 3.0


def _rows(chars: Iterable[Char]) -> list[list[Char]]:
    rows: list[list[Char]] = []
    bounds: list[tuple[float, float]] = []  # (bottom, top) of each row
    for ch in sorted(chars, key=lambda c: (-c.y1, c.x0, c.y0, c.text)):
        height = ch.y1 - ch.y0
        for k in range(len(rows) - 1, max(len(rows) - 4, -1), -1):
            bottom, top = bounds[k]
            overlap = min(top, ch.y1) - max(bottom, ch.y0)
            smaller = min(top - bottom, height)
            if smaller > 0 and overlap >= SAME_LINE_OVERLAP * smaller:
                rows[k].append(ch)
                bounds[k] = (min(bottom, ch.y0), max(top, ch.y1))
                break
        else:
            rows.append([ch])
            bounds.append((ch.y0, ch.y1))
    return rows


PUNCTUATION = frozenset(",.;:")


def _is_superscript(ch: Char, nxt: Char) -> bool:
    """`ch` is set smaller and raised relative to the character after it."""
    return ch.size < 0.8 * nxt.size and ch.y0 > nxt.y0 + 0.2 * nxt.size


def _segments(row: list[Char], spaces: Sequence[float] = ()) -> tuple[Segment, ...]:
    """Split a row into segments; `spaces` are the x centres of space glyphs on it."""
    segments: list[Segment] = []
    text: list[str] = []
    start = end = 0.0
    prev: Char | None = None
    for ch in sorted(row, key=lambda c: (c.x0, -c.y1, c.text)):
        if prev is not None:
            gap = ch.x0 - end
            size = max(ch.size, prev.size)
            resized = size > SIZE_CHANGE * min(ch.size, prev.size)
            if gap > SEGMENT_GAP * size or (resized and gap > size):
                segments.append(Segment("".join(text), start, end))
                text, start = [], ch.x0
            elif gap > SPACE_GAP * size or (gap > 0 and any(end < x < ch.x0 for x in spaces)):
                if not (_is_superscript(prev, ch) and ch.text in PUNCTUATION):
                    text.append(" ")  # but "64m² ," (a space glyph after m²) -> "64m²,"
        else:
            start = ch.x0
        text.append(ch.text)
        end = max(end, ch.x1) if prev is not None else ch.x1
        prev = ch
    if text:
        segments.append(Segment("".join(text), start, end))
    return tuple(segments)


def build_lines(chars: Iterable[Char]) -> list[Line]:
    """Group characters into visual lines, top to bottom.

    Word spaces come from the gaps between visible glyphs, plus space glyphs that sit
    inside such a gap. Space glyphs are not placed as characters themselves: some are
    drawn over neighbouring text and would land in the middle of a word.
    """
    chars = list(chars)
    visible = [c for c in chars if c.text and not c.text.isspace()]
    blanks = [c for c in chars if c.text.isspace()]
    lines: list[Line] = []
    for row in _rows(visible):
        top = max(c.y1 for c in row)
        bottom = min(c.y0 for c in row)
        spaces = [
            (b.x0 + b.x1) / 2 for b in blanks if bottom <= (b.y0 + b.y1) / 2 <= top
        ]
        lines.append(
            Line(
                segments=_segments(row, spaces),
                top=top,
                bottom=bottom,
                size=max(c.size for c in row),
            )
        )
    lines.sort(key=lambda ln: (-ln.top, ln.x0))
    return lines


def build_blocks(lines: Sequence[Line]) -> list[list[Line]]:
    """Split one page's lines into blocks at large vertical gaps."""
    blocks: list[list[Line]] = []
    for prev, line in zip([None, *lines], lines, strict=False):
        if prev is None or prev.bottom - line.bottom > BLOCK_GAP * max(line.size, prev.size):
            blocks.append([line])
        else:
            blocks[-1].append(line)
    return blocks


# --- blocks -> normalized text ------------------------------------------------------

RULE_NUMBER = re.compile(r"^\d+(?:\.\d+)+$")
NUMBERED_RULE = re.compile(r"^\d+(?:\.\d+)+ ")
# A line starting like this begins a new output line even inside a block.
ITEM_START = re.compile(
    r"^(?:"
    r"\d+(?:\.\d+)+(?: |$)"  # rule number: 1.1, 4.1.12
    r"|[A-Z]\) "  # lettered item: A) ... X)
    r"|[•»*]"  # bullets and footnote marks
    r"|(?:Ex|Obs|OBS|Note(?: \d+)?):"
    r")"
)
# "1 ARTICLE 1 – TITLE": the article number is repeated in a box in the margin.
MARGIN_ARTICLE_NUMBER = re.compile(r"^(\d+) (ARTICLE (\d+)\b.*)$")
_HYPHEN_END = re.compile(r"[A-Za-z]-$")


def join_text(left: str, right: str) -> str:
    """Join a wrapped line to the text before it.

    "interme-" + "diary" -> "intermediary"; "his/" + "her" -> "his/her";
    otherwise the two are joined with one space.
    """
    if not left:
        return right
    if _HYPHEN_END.search(left):
        return left[:-1] + right
    if left.endswith("/") and right[:1].isalpha():
        return left + right
    return f"{left} {right}"


def strip_margin_article_number(text: str) -> str:
    m = MARGIN_ARTICLE_NUMBER.match(text)
    return m.group(2) if m and m.group(1) == m.group(3) else text


def _continues_cell(line: Line, row: Line) -> bool:
    """`line` starts under one of the later cells of `row`: a wrapped table cell."""
    return any(abs(line.x0 - s.x0) <= COLUMN_TOLERANCE for s in row.segments[1:])


def _starts_new_line(group: list[Line], current: str, line: Line) -> bool:
    prev = group[-1]
    first = line.text[:1]
    if RULE_NUMBER.match(current) or current.endswith(":"):
        return False  # a bare rule number or a label takes the next line as its text
    if first.islower():
        return False  # a sentence never starts lower-case: this is a wrapped line
    if ITEM_START.match(line.text):
        return True
    if max(line.size, prev.size) > SIZE_CHANGE * min(line.size, prev.size):
        return True  # wrapped text keeps its font size; this is a separate label
    if prev.is_row:
        return not _continues_cell(line, prev)
    return line.is_row


def _side_label(first: Line, line: Line) -> bool:
    """`first` is a paragraph's first line with a figure label printed beside it, and
    `line` wraps the paragraph only (it starts left of the label, as a plain line)."""
    return (
        first.is_row
        and not line.is_row
        and first.x0 - COLUMN_TOLERANCE <= line.x0 < first.segments[1].x0
    )


def normalize(blocks: Iterable[Sequence[Line]]) -> list[str]:
    """Turn blocks of visual lines into one output line per paragraph, item or row.

    A figure label printed beside a paragraph's first line is taken out of the
    paragraph and given its own line: before a bullet or plain paragraph, after a
    numbered rule (so that it stays in that rule's chunk).
    """
    out: list[str] = []
    for block in blocks:
        out.extend(_normalize_block(block))
    return [strip_margin_article_number(text) for text in out]


def _normalize_block(block: Sequence[Line]) -> list[str]:
    out: list[str] = []
    group: list[Line] = []
    current = ""
    label_after: str | None = None
    for line in block:
        if group and _starts_new_line(group, current, line):
            out.extend([current] if label_after is None else [current, label_after])
            group, current, label_after = [], "", None
        if len(group) == 1 and _side_label(group[0], line):
            label = " ".join(s.text for s in group[0].segments[1:])
            current = group[0].segments[0].text
            if NUMBERED_RULE.match(current):
                label_after = label
            else:
                out.append(label)
        group.append(line)
        current = join_text(current, line.text)
    if group:
        out.extend([current] if label_after is None else [current, label_after])
    return out


def _is_detached_number(page: Sequence[Line], i: int) -> bool:
    """Line `i` starts with a rule number that has no text of its own: what follows on
    the line is a separate segment (figure labels), or nothing follows on the page."""
    line = page[i]
    bare = RULE_NUMBER.match(line.segments[0].text) is not None
    return bare and (line.is_row or i == len(page) - 1)


def _heading_awaits_number(page: Sequence[Line], number: str) -> bool:
    """The page opens with an unnumbered heading, and its first rule is a child of
    `number` ("4.4" -> "4.4.1")."""
    if not page or ITEM_START.match(page[0].text) or "ARTICLE " in page[0].text:
        return False
    numbers = (ln.segments[0].text.split(" ")[0] for ln in page)
    first = next((n for n in numbers if RULE_NUMBER.match(n)), "")
    return first.startswith(f"{number}.")


def reattach_rule_numbers(pages: Iterable[Sequence[Line]]) -> list[list[Line]]:
    """Rejoin rule numbers that a page break separated from their heading.

    In the v7.0 PDF one number is printed in the margin of the page before its heading,
    level with a row of figure labels. Left there, it would number the labels and the
    text below them. It is moved only when the next page confirms the match.
    """
    out = [list(page) for page in pages]
    for page, following in zip(out, out[1:], strict=False):
        for i, line in enumerate(page):
            number = line.segments[0].text
            if _is_detached_number(page, i) and _heading_awaits_number(following, number):
                first, *rest = following[0].segments
                heading = replace(first, text=f"{number} {first.text}")
                following[0] = replace(following[0], segments=(heading, *rest))
                if line.is_row:
                    page[i] = replace(line, segments=line.segments[1:])
                else:
                    del page[i]
                break
    return out


def render(pages: Sequence[Sequence[Char]]) -> str:
    """Characters of every page -> the IBJJF_RULES.txt content below the edition line."""
    bodies = [build_lines(c for c in chars if c.y0 >= FOOTER_TOP) for chars in pages]
    out: list[str] = []
    for lines in reattach_rule_numbers(bodies):
        out.extend(normalize(build_blocks(lines)))
    return "\n".join(out) + "\n"


def full_text(pages: Sequence[Sequence[Char]]) -> str:
    """All text in the PDF, footers included, for the edition check."""
    return "\n".join(line.text for chars in pages for line in build_lines(chars))


# --- PDF reading --------------------------------------------------------------------


def read_pdf(pdf_path: Path) -> list[list[Char]]:
    """Characters of every page, in page order. Raises PrepareError if unreadable."""
    if not pdf_path.is_file():
        raise PrepareError(f"PDF not found: {pdf_path}")

    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTChar, LTContainer, LTItem
    from pdfminer.pdfexceptions import PDFException
    from pdfminer.psexceptions import PSException

    def walk(obj: LTItem) -> Iterator[LTChar]:
        if isinstance(obj, LTChar):
            yield obj
        elif isinstance(obj, LTContainer):
            for child in obj:
                yield from walk(child)

    try:
        pages = [
            [Char(c.get_text(), c.x0, c.x1, c.y0, c.y1, c.size) for c in walk(page)]
            for page in extract_pages(pdf_path, laparams=None)
        ]
    except (PDFException, PSException, OSError, ValueError, TypeError, KeyError) as exc:
        raise PrepareError(f"could not read PDF {pdf_path}: {exc}") from exc
    if not any(pages):
        raise PrepareError(f"no text found in PDF {pdf_path}")
    return pages


# --- entry point --------------------------------------------------------------------


def write_atomic(path: Path, text: str) -> None:
    """Write `text` to `path` via a temporary file and one rename.

    Readers see either the old file or the complete new one, and a failure never
    leaves a partial file behind.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def prepare(pdf_path: Path, out_path: Path, force: bool = False) -> str:
    """Extract, verify and write the rules text. Returns the text written.

    The PDF is read and checked in full before anything is written. An existing output
    file with different content is only replaced when `force` is set, so a hand-edited
    rules file is never overwritten by accident.
    """
    pages = read_pdf(pdf_path)
    edition = check_edition(full_text(pages))
    text = edition_header(edition) + render(pages)
    if not force and out_path.exists() and out_path.read_bytes() != text.encode("utf-8"):
        raise PrepareError(
            f"{out_path} already exists with different content; "
            "pass --force to replace it, or -o to write elsewhere"
        )
    write_atomic(out_path, text)
    return text


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="bjj-prepare",
        description="Extract the official IBJJF Rules Book PDF into the plain-text file "
        f"that bjj-ingest reads. Supported editions: {'; '.join(e.name for e in EDITIONS)}.",
    )
    parser.add_argument("pdf", type=Path, help="path to the official IBJJF Rules Book PDF")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=RULES_PATH,
        help=f"where to write the text (default: {RULES_PATH.name} in the repository root)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace the output file if it exists with different content",
    )
    args = parser.parse_args(argv)
    try:
        text = prepare(args.pdf, args.output, force=args.force)
    except PrepareError as exc:
        sys.exit(f"bjj-prepare: {exc}\nNothing was written.")
    lines = text.splitlines()
    print(f"Wrote {args.output} ({len(lines)} lines). {lines[0]}")
