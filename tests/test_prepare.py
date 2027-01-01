"""Tests for bjj-prepare (PDF -> IBJJF_RULES.txt).

Everything here is synthetic: invented rule text, hand-built character positions, and
a minimal PDF assembled in the test. No rulebook text is used. The only strings taken
from the real PDF are its edition markers (version and date lines).
"""

import os
from pathlib import Path

import pytest

from bjj_rules_rag import prepare as P
from bjj_rules_rag.chunking import SECTION_SEP, chunk_rules
from bjj_rules_rag.prepare import (
    BLOCK_GAP,
    EDITIONS,
    FOOTER_TOP,
    Char,
    EditionError,
    PrepareError,
    build_blocks,
    build_lines,
    check_edition,
    join_text,
    normalize,
    render,
    strip_margin_article_number,
)

FOOTER_MARKER = "VERSION 6.1 2024©ALL RIGHTS RESERVED"
V61, V70 = EDITIONS
V61_HEADER = "Edition: IBJJF Rules Book, June 2024 (version 6.1)\n"
V70_HEADER = "Edition: IBJJF Rules Book, November 2026 (version 7.0)\n"

# --- helpers: synthetic characters -------------------------------------------------

CHAR_W = 5.0  # advance width of every synthetic glyph at 10pt


def word_chars(text: str, x: float, y: float, size: float = 10.0) -> list[Char]:
    """Glyphs for `text` starting at x on baseline y, with real space glyphs."""
    width = CHAR_W * size / 10
    return [
        Char(ch, x + i * width, x + (i + 1) * width, y, y + size, size)
        for i, ch in enumerate(text)
    ]


def line(text: str, y: float, x: float = 100.0, size: float = 10.0) -> list[Char]:
    return word_chars(text, x, y, size)


def lines_of(*chars_per_line: list[Char]) -> list[str]:
    chars = [c for group in chars_per_line for c in group]
    return normalize(build_blocks(build_lines(chars)))


# --- join_text ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("left", "right", "joined"),
    [
        ("the demo ref-", "eree said", "the demo referee said"),
        ("his/", "her mat", "his/her mat"),
        ("a plain", "wrap", "a plain wrap"),
        ("", "first", "first"),
        ("ends with dash -", "next", "ends with dash - next"),  # spaced dash is kept
        ("2-", "by 1 sample", "2- by 1 sample"),  # digit before the hyphen: not a wrap
    ],
)
def test_join_text(left, right, joined):
    assert join_text(left, right) == joined


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3 ARTICLE 3 - SAMPLE", "ARTICLE 3 - SAMPLE"),
        ("12 ARTICLE 12 - SAMPLE", "ARTICLE 12 - SAMPLE"),
        ("4 ARTICLE 3 - SAMPLE", "4 ARTICLE 3 - SAMPLE"),  # numbers disagree: keep
        ("ARTICLE 3 - SAMPLE", "ARTICLE 3 - SAMPLE"),
    ],
)
def test_strip_margin_article_number(text, expected):
    assert strip_margin_article_number(text) == expected


# --- characters -> lines --------------------------------------------------------------


def test_chars_are_grouped_into_lines_top_to_bottom():
    chars = line("lower line", 500) + line("upper line", 520)
    assert [ln.text for ln in build_lines(chars)] == ["upper line", "lower line"]


def test_line_order_does_not_depend_on_input_order():
    chars = line("first demo line", 600) + line("second demo line", 588)
    assert build_lines(chars) == build_lines(list(reversed(chars)))


def test_spaces_come_from_gaps_not_space_glyphs():
    # Number and text drawn as separate runs with a gap and no space glyph.
    chars = word_chars("9.9", 70, 500) + word_chars("Demo rule.", 100, 500)
    assert [ln.text for ln in build_lines(chars)] == ["9.9 Demo rule."]


def test_space_glyph_overlapping_a_digit_does_not_split_it():
    digits = [Char("1", 101.3, 104.6, 500, 506, 6.0), Char("9", 104.6, 107.9, 500, 506, 6.0)]
    spaces = [Char(" ", 100.0 + 2.1 * i, 102.1 + 2.1 * i, 498, 508, 10.0) for i in range(4)]
    text = word_chars("Demo", 112.0, 500, 6.0)
    assert [ln.text for ln in build_lines(digits + spaces + text)] == ["19 Demo"]


def test_superscript_before_punctuation_gets_no_space():
    chars = (
        word_chars("64m", 100, 500)
        + [Char("2", 115.0, 118.0, 503, 509, 6.0)]
        + [Char(" ", 118.0, 120.0, 500, 510, 10.0)]
        + word_chars(", demo", 120.0, 500)
    )
    assert build_lines(chars)[0].text == "64m2, demo"


def test_wide_gap_splits_a_line_into_segments():
    chars = word_chars("CELL ONE", 100, 500) + word_chars("CELL TWO", 300, 500)
    (ln,) = build_lines(chars)
    assert [s.text for s in ln.segments] == ["CELL ONE", "CELL TWO"]
    assert ln.is_row and ln.text == "CELL ONE CELL TWO"


def test_blocks_split_at_large_vertical_gaps():
    chars = line("para one a", 600) + line("para one b", 588) + line("para two", 560)
    blocks = build_blocks(build_lines(chars))
    assert [[ln.text for ln in b] for b in blocks] == [["para one a", "para one b"], ["para two"]]
    assert 600 - 588 <= BLOCK_GAP * 10 < 588 - 560


# --- normalize --------------------------------------------------------------------------


def test_wrapped_paragraph_is_rejoined_and_dehyphenated():
    assert lines_of(
        line("9.1 The demo referee shall wear a sam-", 600, x=70),
        line("ple sash at every demo event.", 588),
    ) == ["9.1 The demo referee shall wear a sample sash at every demo event."]


def test_items_start_new_lines_inside_a_block():
    assert lines_of(
        line("9.1 First demo rule.", 600, x=70),
        line("• A demo bullet.", 588),
        line("Obs: A demo observation.", 576),
        line("A) A lettered demo item.", 564),
        line("9.2 Second demo rule.", 552, x=70),
    ) == [
        "9.1 First demo rule.",
        "• A demo bullet.",
        "Obs: A demo observation.",
        "A) A lettered demo item.",
        "9.2 Second demo rule.",
    ]


def test_bare_rule_number_takes_the_next_line_as_its_text():
    # The number sits on its own visual line, slightly above its text.
    assert lines_of(
        line("9.4.5", 600, x=70),
        line("• Demo text that belongs to the number above.", 588),
    ) == ["9.4.5 • Demo text that belongs to the number above."]


def test_label_with_colon_takes_the_next_line():
    assert lines_of(line("DEMO LABEL:", 600), line("Demo value.", 588)) == [
        "DEMO LABEL: Demo value."
    ]


def test_lower_case_line_always_continues():
    assert lines_of(line("Demo sentence that", 600), line("continues here.", 588)) == [
        "Demo sentence that continues here."
    ]


def test_table_rows_stay_one_per_line_and_wrapped_cells_rejoin():
    rows = (
        word_chars("1", 100, 600, 7) + word_chars("First demo move", 300, 600, 7),
        word_chars("2", 100, 589, 7) + word_chars("Second demo move that", 300, 589, 7),
        word_chars("wraps into the cell", 300, 578, 7),
        word_chars("3", 100, 567, 7) + word_chars("Third demo move", 300, 567, 7),
    )
    assert lines_of(*rows) == [
        "1 First demo move",
        "2 Second demo move that wraps into the cell",
        "3 Third demo move",
    ]


def test_font_size_change_starts_a_new_line():
    assert lines_of(line("DEMO FIGURE LABEL", 600, size=7), line("DEMO OTHER LABEL", 592)) == [
        "DEMO FIGURE LABEL",
        "DEMO OTHER LABEL",
    ]


def test_side_label_goes_before_a_bullet():
    first = line("• A demo bullet that wr-", 600) + word_chars("Side Label", 240, 600, 7)
    assert lines_of(first, line("aps onto a second line.", 588)) == [
        "Side Label",
        "• A demo bullet that wraps onto a second line.",
    ]


def test_side_label_goes_after_a_numbered_rule():
    first = line("9.3 A demo rule that", 600, x=70) + word_chars("SIDE LABEL", 400, 600, 8)
    assert lines_of(first, line("wraps under a hanging indent.", 588)) == [
        "9.3 A demo rule that wraps under a hanging indent.",
        "SIDE LABEL",
    ]


def test_margin_article_number_is_removed():
    chars = word_chars("4", 85, 600) + word_chars("ARTICLE 4 - DEMO TITLE", 100, 600)
    assert lines_of(chars) == ["ARTICLE 4 - DEMO TITLE"]


def test_render_drops_footer_and_page_numbers():
    page = (
        line("ARTICLE 1 - DEMO", 700)
        + line("1.1 Demo rule.", 676, x=70)
        + line("7", 32.5, x=540)  # page number
        + line(FOOTER_MARKER, 10, x=450, size=5)
    )
    assert all(c.y0 < FOOTER_TOP for c in line("7", 32.5) + line(FOOTER_MARKER, 10, size=5))
    assert render([page]) == "ARTICLE 1 - DEMO\n1.1 Demo rule.\n"


def test_paragraphs_do_not_continue_across_pages():
    assert render([line("Demo end of page", 100), line("Demo top of page", 700)]) == (
        "Demo end of page\nDemo top of page\n"
    )


# --- rule numbers detached from their heading by a page break ----------------------------


def _detached_number_pages(
    number: str = "7.4", heading: str = "Demo Heading (4 points)", child: str = "7.4.1"
) -> list[list[Char]]:
    """The number sits in the margin of page 1, level with a row of small figure labels
    and above more text of rule 7.3; its heading is the first line of page 2."""
    return [
        line("7.3 Demo Hold (2 points)", 236, x=70)
        + word_chars(number, 70, 200)
        + word_chars("DEMO LABEL:", 130, 200, 7)
        + word_chars("OTHER LABEL", 380, 200, 7)
        + line("• Text that belongs to rule 7.3.", 80),
        line(heading, 730)
        + line(child, 718, x=70)
        + line("When the demo athlete is on top.", 706),
    ]


def test_detached_rule_number_rejoins_its_heading_on_the_next_page():
    assert render(_detached_number_pages()).splitlines() == [
        "7.3 Demo Hold (2 points)",
        "DEMO LABEL: OTHER LABEL",
        "• Text that belongs to rule 7.3.",
        "7.4 Demo Heading (4 points)",
        "7.4.1 When the demo athlete is on top.",
    ]


def test_detached_rule_number_alone_on_the_last_line_rejoins_its_heading():
    pages = _detached_number_pages()
    pages[0] = line("7.3 Demo Hold (2 points)", 236, x=70) + line("7.4", 80, x=70)
    assert render(pages).splitlines() == [
        "7.3 Demo Hold (2 points)",
        "7.4 Demo Heading (4 points)",
        "7.4.1 When the demo athlete is on top.",
    ]


@pytest.mark.parametrize(
    "changed",
    [
        {"child": "7.5.1"},  # the next page is about another rule
        {"child": "7.41"},  # shares the digits, but is not a child of 7.4
        {"heading": "7.4 Demo Heading (4 points)"},  # the heading has its number already
        {"heading": "ARTICLE 8 - DEMO ARTICLE"},
        {"heading": "• A demo bullet"},
    ],
)
def test_bare_rule_number_stays_put_unless_the_next_page_continues_it(changed):
    out = render(_detached_number_pages(**changed)).splitlines()
    assert out[1] == "7.4 DEMO LABEL: OTHER LABEL"
    assert out[3] == changed.get("heading", "Demo Heading (4 points)")


# --- edition check ----------------------------------------------------------------------


@pytest.mark.parametrize("edition", EDITIONS, ids=lambda e: e.name)
def test_edition_check_identifies_each_supported_edition(edition):
    text = "cover\n" + "\n".join(edition.markers) + "\nback cover"
    assert check_edition(text) == edition


@pytest.mark.parametrize(
    ("edition", "dropped"), [(e, m) for e in EDITIONS for m in e.markers]
)
def test_edition_check_rejects_a_missing_marker(edition, dropped):
    # For v7.0 the back-cover line "VERSION 7.0" is also the start of the footer line,
    # so this fails if markers are matched as substrings instead of whole lines.
    text = "\n".join(m for m in edition.markers if m != dropped)
    with pytest.raises(EditionError, match="Missing edition markers") as exc:
        check_edition(text)
    assert repr(dropped) in str(exc.value)


def test_edition_check_rejects_a_pdf_matching_two_editions():
    with pytest.raises(EditionError, match="more than one edition"):
        check_edition("\n".join(V61.markers + V70.markers))


def test_edition_check_reports_versions_found():
    with pytest.raises(EditionError) as exc:
        check_edition("JAN 2028\nVERSION 8.0 2028©ALL RIGHTS RESERVED")
    message = str(exc.value)
    assert "VERSION 8.0" in message
    assert V61.name in message and V70.name in message
    assert "ibjjf.com" in message


# --- prepare(): determinism, failures, overwrite guard ------------------------------------


def _fake_pages(edition: bool = True) -> list[list[Char]]:
    footer = line(FOOTER_MARKER if edition else "VERSION 9.9", 10, x=450, size=5)
    cover = line("JUN.2024", 700) + footer
    body = (
        line("RULES BOOK", 740)
        + line("ARTICLE 1 - DEMO ARTICLE", 716)
        + line("1.1 A first demo rule that wr-", 692, x=70)
        + line("aps onto the next line.", 680)
        + line("1.2 A second demo rule.", 656, x=70)
        + footer
    )
    back = line("JUNE 2024", 700) + line("VERSION 6.2", 680)
    return [cover, body, back]


@pytest.fixture
def fake_pdf(tmp_path, monkeypatch):
    pdf = tmp_path / "rules.pdf"
    pdf.write_bytes(b"%PDF-stub")
    state = {"edition": True}
    monkeypatch.setattr(P, "read_pdf", lambda path: _fake_pages(state["edition"]))
    return pdf, state


def test_prepare_is_deterministic(fake_pdf, tmp_path):
    pdf, _ = fake_pdf
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    P.prepare(pdf, a)
    P.prepare(pdf, b)
    assert a.read_bytes() == b.read_bytes()
    assert a.read_text(encoding="utf-8") == (
        V61_HEADER + "JUN.2024\nRULES BOOK\nARTICLE 1 - DEMO ARTICLE\n"
        "1.1 A first demo rule that wraps onto the next line.\n"
        "1.2 A second demo rule.\nJUNE 2024\nVERSION 6.2\n"
    )


def test_prepare_output_is_chunkable(fake_pdf, tmp_path):
    pdf, _ = fake_pdf
    text = P.prepare(pdf, tmp_path / "out.txt")
    art = SECTION_SEP.join(["RULES BOOK", "ARTICLE 1 - DEMO ARTICLE"])
    assert [(c.source_section, c.text) for c in chunk_rules(text)] == [
        (f"{art}{SECTION_SEP}1.1", "1.1 A first demo rule that wraps onto the next line."),
        (f"{art}{SECTION_SEP}1.2", "1.2 A second demo rule.\nJUNE 2024\nVERSION 6.2"),
    ]


def test_wrong_edition_writes_nothing(fake_pdf, tmp_path):
    pdf, state = fake_pdf
    state["edition"] = False
    out = tmp_path / "out.txt"
    with pytest.raises(EditionError):
        P.prepare(pdf, out)
    assert list(tmp_path.iterdir()) == [pdf]


def test_wrong_edition_leaves_existing_output_untouched(fake_pdf, tmp_path):
    pdf, state = fake_pdf
    out = tmp_path / "out.txt"
    out.write_text("previous content\n", encoding="utf-8")
    state["edition"] = False
    with pytest.raises(EditionError):
        P.prepare(pdf, out, force=True)
    assert out.read_text(encoding="utf-8") == "previous content\n"


def test_failed_write_leaves_no_partial_file(fake_pdf, tmp_path, monkeypatch):
    pdf, _ = fake_pdf
    out = tmp_path / "out.txt"

    def broken_replace(src, dst):
        assert Path(src).read_text(encoding="utf-8")  # the temp file was fully written
        raise OSError("simulated disk failure")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(OSError, match="simulated"):
        P.prepare(pdf, out)
    assert list(tmp_path.iterdir()) == [pdf]  # no output, no leftover temp file


def test_existing_different_output_is_not_overwritten_without_force(fake_pdf, tmp_path):
    pdf, _ = fake_pdf
    out = tmp_path / "out.txt"
    out.write_text("hand-edited\n", encoding="utf-8")
    with pytest.raises(PrepareError, match="--force"):
        P.prepare(pdf, out)
    assert out.read_text(encoding="utf-8") == "hand-edited\n"
    P.prepare(pdf, out, force=True)
    assert out.read_text(encoding="utf-8").startswith(V61_HEADER)


def test_existing_identical_output_is_accepted(fake_pdf, tmp_path):
    pdf, _ = fake_pdf
    out = tmp_path / "out.txt"
    text = P.prepare(pdf, out)
    assert P.prepare(pdf, out) == text


# --- real PDF reading (minimal synthetic PDF) --------------------------------------------


def _pdf_escape(text: str) -> bytes:
    raw = text.encode("cp1252")  # WinAnsiEncoding
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def make_pdf(pages: list[list[tuple[float, float, float, str]]]) -> bytes:
    """A minimal PDF; each page is a list of (x, y, font size, text) in Helvetica."""
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",  # page tree, filled in below
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    kids = []
    for texts in pages:
        stream = b"".join(
            b"BT /F1 %g Tf %g %g Td (%s) Tj ET\n" % (size, x, y, _pdf_escape(t))
            for x, y, size, t in texts
        )
        objects.append(b"<< /Length %d >>\nstream\n%sendstream" % (len(stream), stream))
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % len(objects)
        )
        kids.append(len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kids),
        len(kids),
    )
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


FOOTER = (450.0, 10.0, 5.0, FOOTER_MARKER)
MINI_PDF_PAGES = [
    [(250, 700, 20, "JUN.2024"), FOOTER],
    [
        (100, 740, 10, "RULES BOOK"),
        (100, 716, 10, "ARTICLE 1 - DEMO ARTICLE"),
        (70, 692, 10, "1.1"),
        (100, 692, 10, "A first demo rule that wr-"),
        (100, 680, 10, "aps onto the next line."),
        (70, 656, 10, "1.2"),
        (100, 656, 10, "A second demo rule."),
        (540, 32.5, 10, "2"),
        FOOTER,
    ],
    [(250, 700, 12, "JUNE 2024"), (250, 680, 12, "VERSION 6.2")],
]


def test_read_pdf_end_to_end_on_a_synthetic_pdf(tmp_path):
    pdf = tmp_path / "mini.pdf"
    pdf.write_bytes(make_pdf(MINI_PDF_PAGES))
    out = tmp_path / "IBJJF_RULES.txt"
    first = P.prepare(pdf, out)
    assert first == (
        V61_HEADER + "JUN.2024\nRULES BOOK\nARTICLE 1 - DEMO ARTICLE\n"
        "1.1 A first demo rule that wraps onto the next line.\n"
        "1.2 A second demo rule.\nJUNE 2024\nVERSION 6.2\n"
    )
    second = tmp_path / "again.txt"
    P.prepare(pdf, second)
    assert second.read_bytes() == out.read_bytes()


def _mini_pages(replacements: dict[str, str]) -> list[list[tuple[float, float, float, str]]]:
    return [[(x, y, size, replacements.get(t, t)) for x, y, size, t in p] for p in MINI_PDF_PAGES]


V70_MINI_PDF_PAGES = _mini_pages(
    {
        "JUN.2024": "NOV 2026",
        FOOTER_MARKER: "VERSION 7.0 2026©ALL RIGHTS RESERVED",
        "JUNE 2024": "NOVEMBER 2026",
        "VERSION 6.2": "VERSION 7.0",
    }
)


def test_v70_pdf_is_extracted_deterministically_with_its_edition_recorded(tmp_path):
    pdf = tmp_path / "mini.pdf"
    pdf.write_bytes(make_pdf(V70_MINI_PDF_PAGES))
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    P.prepare(pdf, a)
    P.prepare(pdf, b)
    assert a.read_bytes() == b.read_bytes()
    assert a.read_text(encoding="utf-8").startswith(V70_HEADER + "NOV 2026\nRULES BOOK\n")


def test_read_pdf_rejects_unknown_edition_pdf(tmp_path):
    pages = _mini_pages({FOOTER_MARKER: "VERSION 8.0 2028©ALL RIGHTS RESERVED"})
    pdf = tmp_path / "other.pdf"
    pdf.write_bytes(make_pdf(pages))
    with pytest.raises(EditionError, match="VERSION 8.0"):
        P.prepare(pdf, tmp_path / "out.txt")
    assert not (tmp_path / "out.txt").exists()


@pytest.mark.parametrize("content", [b"", b"not a pdf at all", b"%PDF-1.4\n1 0 obj\n<<"])
def test_unreadable_pdf_fails_before_writing(tmp_path, content):
    pdf = tmp_path / "broken.pdf"
    pdf.write_bytes(content)
    with pytest.raises(PrepareError):
        P.prepare(pdf, tmp_path / "out.txt")
    assert not (tmp_path / "out.txt").exists()


def test_missing_pdf_fails_before_writing(tmp_path):
    with pytest.raises(PrepareError, match="not found"):
        P.prepare(tmp_path / "missing.pdf", tmp_path / "out.txt")
    assert list(tmp_path.iterdir()) == []


# --- CLI --------------------------------------------------------------------------------


def test_cli_reports_failure_and_writes_nothing(tmp_path, capsys):
    out = tmp_path / "out.txt"
    with pytest.raises(SystemExit) as exc:
        P.main([str(tmp_path / "missing.pdf"), "-o", str(out)])
    assert "Nothing was written" in str(exc.value.code)
    assert not out.exists()


def test_cli_writes_output(tmp_path, capsys):
    pdf = tmp_path / "mini.pdf"
    pdf.write_bytes(make_pdf(MINI_PDF_PAGES))
    out = tmp_path / "out.txt"
    P.main([str(pdf), "-o", str(out)])
    assert out.exists()
    printed = capsys.readouterr().out
    assert "Wrote" in printed and V61.name in printed


def test_default_output_path_matches_the_one_ingestion_reads():
    from bjj_rules_rag.app import RULES_PATH

    assert P.RULES_PATH == RULES_PATH
