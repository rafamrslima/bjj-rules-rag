"""Tests for chunk_rules.

All fixture text is synthetic: invented article titles and rules written in the
same layout as the normalized rulebook text. No real rulebook text is used.
"""

import math

import pytest

from bjj_rules_rag.chunking import (
    BOOKLETS,
    HEADING_MAX_CHARS,
    KEEP_WITH_PREVIOUS,
    MAX_UNIT_CHARS,
    SECTION_SEP,
    chunk_rules,
)

BOOKLET = "RULES BOOK"
OTHER_BOOKLET = "COMPETITION FORMAT MANUAL"
assert BOOKLET in BOOKLETS and OTHER_BOOKLET in BOOKLETS


def doc(*lines: str) -> str:
    return "\n".join(lines) + "\n"


def pairs(content: str) -> list[tuple[str, str]]:
    return [(c.source_section, c.text) for c in chunk_rules(content)]


def sec(*parts: str) -> str:
    return SECTION_SEP.join(parts)


# --- empty / trivial input -------------------------------------------------


@pytest.mark.parametrize("content", ["", "\n\n", "   \n\t\n", "1 2\n4 5 6\n"])
def test_empty_or_meaningless_input_returns_empty_list(content):
    assert chunk_rules(content) == []


def test_text_before_any_section_is_dropped():
    content = doc("Some preface line.", BOOKLET, "Booklet intro before any article.")
    assert chunk_rules(content) == []


# --- hierarchy and section paths -------------------------------------------


def test_numbered_hierarchy_builds_section_path():
    content = doc(
        BOOKLET,
        "ARTICLE 1 - SAMPLE OFFICIALS",
        "1.1 Duties of the Mat Judge",
        "1.1.1 The mat judge shall wear a green sash.",
        "1.1.2 The mat judge shall count aloud.",
        "1.2 The scoreboard is operated by a trained volunteer.",
    )
    art = sec(BOOKLET, "ARTICLE 1 - SAMPLE OFFICIALS")
    assert pairs(content) == [
        (sec(art, "1.1 Duties of the Mat Judge", "1.1.1"),
         "1.1.1 The mat judge shall wear a green sash."),
        (sec(art, "1.1 Duties of the Mat Judge", "1.1.2"),
         "1.1.2 The mat judge shall count aloud."),
        (sec(art, "1.2"), "1.2 The scoreboard is operated by a trained volunteer."),
    ]


def test_lettered_items_under_heading_with_continuation_lines():
    content = doc(
        "ARTICLE 2 - SAMPLE PENALTIES",
        "2.1 Minor Infractions",
        "A) Stalling for too long.",
        "B) Leaving the mat area",
        "without the referee's permission.",
        "2.2 A final plain rule.",
    )
    art = "ARTICLE 2 - SAMPLE PENALTIES"
    assert pairs(content) == [
        (sec(art, "2.1 Minor Infractions", "A)"), "A) Stalling for too long."),
        (sec(art, "2.1 Minor Infractions", "B)"),
         "B) Leaving the mat area\nwithout the referee's permission."),
        (sec(art, "2.2"), "2.2 A final plain rule."),
    ]


def test_text_directly_under_article_is_a_chunk_labelled_by_article():
    content = doc(BOOKLET, "ARTICLE 3 - SAMPLE SCOPE", "This article applies to demo events.")
    assert pairs(content) == [
        (sec(BOOKLET, "ARTICLE 3 - SAMPLE SCOPE"), "This article applies to demo events."),
    ]


def test_new_article_resets_numbered_stack():
    content = doc(
        "ARTICLE 1 - FIRST",
        "1.1 Heading One",
        "1.1.1 Child rule.",
        "ARTICLE 2 - SECOND",
        "2.1 Plain rule in second article.",
    )
    assert pairs(content) == [
        (sec("ARTICLE 1 - FIRST", "1.1 Heading One", "1.1.1"), "1.1.1 Child rule."),
        (sec("ARTICLE 2 - SECOND", "2.1"), "2.1 Plain rule in second article."),
    ]


def test_new_booklet_resets_article():
    content = doc(
        BOOKLET,
        "ARTICLE 1 - FIRST",
        "1.1 Rule in the first booklet.",
        OTHER_BOOKLET,
        "Intro text with no article yet is dropped.",
        "1.1 Rule in the second booklet.",
    )
    assert pairs(content) == [
        (sec(BOOKLET, "ARTICLE 1 - FIRST", "1.1"), "1.1 Rule in the first booklet."),
        (sec(OTHER_BOOKLET, "1.1"), "1.1 Rule in the second booklet."),
    ]


def test_unknown_booklet_like_title_is_plain_text():
    content = doc("ARTICLE 1 - FIRST", "1.1 Rule.", "SAMPLE MADE UP HANDBOOK")
    assert pairs(content) == [
        (sec("ARTICLE 1 - FIRST", "1.1"), "1.1 Rule.\nSAMPLE MADE UP HANDBOOK")
    ]


def test_sibling_number_with_common_prefix_is_not_treated_as_child():
    # "1.10" must not be considered a descendant of "1.1".
    content = doc(
        "ARTICLE 1 - FIRST",
        "1.1 Heading One",
        "1.1.1 Child rule.",
        "1.10 Tenth rule.",
    )
    assert pairs(content) == [
        (sec("ARTICLE 1 - FIRST", "1.1 Heading One", "1.1.1"), "1.1.1 Child rule."),
        (sec("ARTICLE 1 - FIRST", "1.10"), "1.10 Tenth rule."),
    ]


def test_deep_nesting_pops_back_to_correct_ancestor():
    content = doc(
        "ARTICLE 4 - DEPTH",
        "4.1 Outer Heading",
        "4.1.1 Inner Heading",
        "4.1.1.1 Deepest rule.",
        "4.1.2 Back at the inner level.",
    )
    art = "ARTICLE 4 - DEPTH"
    assert pairs(content) == [
        (sec(art, "4.1 Outer Heading", "4.1.1 Inner Heading", "4.1.1.1"), "4.1.1.1 Deepest rule."),
        (sec(art, "4.1 Outer Heading", "4.1.2"), "4.1.2 Back at the inner level."),
    ]


# --- heading detection -----------------------------------------------------


def test_short_numbered_line_with_children_is_heading_not_chunk():
    content = doc("ARTICLE 1 - FIRST", "1.1 Short Heading", "1.1.1 Child.")
    result = pairs(content)
    assert result == [(sec("ARTICLE 1 - FIRST", "1.1 Short Heading", "1.1.1"), "1.1.1 Child.")]
    assert all(text != "1.1 Short Heading" for _, text in result)


def test_short_numbered_line_followed_by_sibling_is_own_chunk():
    content = doc("ARTICLE 1 - FIRST", "1.1 Short rule.", "1.2 Next rule.")
    assert pairs(content) == [
        (sec("ARTICLE 1 - FIRST", "1.1"), "1.1 Short rule."),
        (sec("ARTICLE 1 - FIRST", "1.2"), "1.2 Next rule."),
    ]


@pytest.mark.parametrize("next_line", ["ARTICLE 2 - SECOND", BOOKLET])
def test_short_numbered_line_followed_by_article_or_booklet_is_own_chunk(next_line):
    content = doc("ARTICLE 1 - FIRST", "1.1 Short rule.", next_line, "1.1.1 Unrelated.")
    assert pairs(content)[0] == (sec("ARTICLE 1 - FIRST", "1.1"), "1.1 Short rule.")


def test_last_numbered_line_in_document_is_own_chunk():
    content = doc("ARTICLE 1 - FIRST", "1.1 Short rule.", "trailing text")
    assert pairs(content) == [(sec("ARTICLE 1 - FIRST", "1.1"), "1.1 Short rule.\ntrailing text")]


def test_heading_length_boundary():
    at_limit = "1.1 " + "H" * (HEADING_MAX_CHARS - 4)
    over_limit = "1.1 " + "H" * (HEADING_MAX_CHARS - 3)
    assert len(at_limit) == HEADING_MAX_CHARS

    assert pairs(doc("ARTICLE 1 - FIRST", at_limit, "1.1.1 Child.")) == [
        (sec("ARTICLE 1 - FIRST", at_limit, "1.1.1"), "1.1.1 Child."),
    ]
    # Too long to be a heading: it is a rule of its own, labelled by number.
    assert pairs(doc("ARTICLE 1 - FIRST", over_limit, "1.1.1 Child.")) == [
        (sec("ARTICLE 1 - FIRST", "1.1"), over_limit),
        (sec("ARTICLE 1 - FIRST", "1.1", "1.1.1"), "1.1.1 Child."),
    ]


def test_long_numbered_rule_followed_by_lettered_items():
    long_rule = (
        "3.1 " + "The athlete must observe every item listed below during the demo bout. " * 2
    )
    long_rule = long_rule.strip()
    assert len(long_rule) > HEADING_MAX_CHARS
    content = doc("ARTICLE 3 - DEMO", long_rule, "A) First item.", "B) Second item.")
    assert pairs(content) == [
        (sec("ARTICLE 3 - DEMO", "3.1"), long_rule),
        (sec("ARTICLE 3 - DEMO", "3.1", "A)"), "A) First item."),
        (sec("ARTICLE 3 - DEMO", "3.1", "B)"), "B) Second item."),
    ]


def test_heading_detection_looks_past_text_lines():
    # Intro text between a heading and its first child becomes its own chunk
    # under the heading's path; the heading line itself is not in the body.
    content = doc("ARTICLE 1 - FIRST", "1.1 Short Heading", "Intro sentence.", "1.1.1 Child.")
    assert pairs(content) == [
        (sec("ARTICLE 1 - FIRST", "1.1 Short Heading"), "Intro sentence."),
        (sec("ARTICLE 1 - FIRST", "1.1 Short Heading", "1.1.1"), "1.1.1 Child."),
    ]


# --- dropped lines and the end marker ------------------------------------------


def test_blank_lines_and_figure_labels_are_dropped():
    content = doc(
        "ARTICLE 5 - FIGURES",
        "5.1 Rule with figures.",
        "",
        "1 2",
        "   ",
        "4 5 6",
        "Text after the figures.",
    )
    assert pairs(content) == [
        (sec("ARTICLE 5 - FIGURES", "5.1"), "5.1 Rule with figures.\nText after the figures."),
    ]


def test_lines_are_stripped():
    content = doc("  ARTICLE 1 - FIRST  ", "\t1.1 Indented rule.  ", "   continuation   ")
    assert pairs(content) == [(sec("ARTICLE 1 - FIRST", "1.1"), "1.1 Indented rule.\ncontinuation")]


@pytest.mark.parametrize(
    "marker_line",
    [
        "2014-2024©INTERNATIONAL BRAZILIAN",  # v6.1 back cover
        "2014-2026©INTERNATIONAL BRAZILIAN",  # v7.0 back cover: only the year differs
        "2014-2026©INTERNATIONAL BRAZILIAN SAMPLE FOOTER",
        "   2014-2026©INTERNATIONAL BRAZILIAN",
    ],
)
def test_parsing_stops_at_end_marker(marker_line):
    content = doc(
        "ARTICLE 1 - FIRST",
        "1.1 Kept rule.",
        marker_line,
        "1.2 Ignored rule.",
        "ARTICLE 2 - IGNORED",
        "2.1 Also ignored.",
    )
    assert pairs(content) == [(sec("ARTICLE 1 - FIRST", "1.1"), "1.1 Kept rule.")]


# --- oversized units -------------------------------------------------------

LINE_LEN = 99  # 20 lines joined by "\n" -> 1999 chars -> 2 parts, target 999.5


def _filler(i: int) -> str:
    text = f"Filler sentence number {i:02d} "
    return text + "y" * (LINE_LEN - len(text))


def _oversized_lines(keep_line: str | None = None) -> list[str]:
    first = "9.1 " + "x" * (LINE_LEN - 4)
    lines = [first] + [_filler(i) for i in range(1, 20)]
    if keep_line is not None:
        lines[11] = (keep_line + " " + "k" * LINE_LEN)[:LINE_LEN]
    assert all(len(line) == LINE_LEN for line in lines)
    return lines


def test_unit_at_max_chars_is_not_split():
    first = "9.1 rule"
    text = first + "\n" + "z" * (MAX_UNIT_CHARS - len(first) - 1)
    assert len(text) == MAX_UNIT_CHARS
    assert pairs(doc("ARTICLE 9 - LONG", text)) == [(sec("ARTICLE 9 - LONG", "9.1"), text)]


def test_unit_over_max_chars_is_split_into_numbered_parts():
    lines = _oversized_lines()
    content = doc("ARTICLE 9 - LONG", *lines)
    base = sec("ARTICLE 9 - LONG", "9.1")
    assert pairs(content) == [
        (f"{base} (part 1/2)", "\n".join(lines[:11])),
        (f"{base} (part 2/2)", "\n".join(lines[11:])),
    ]


@pytest.mark.parametrize("prefix", KEEP_WITH_PREVIOUS)
def test_keep_with_previous_line_stays_with_previous_part(prefix):
    # Without the rule, line 11 would start part 2 (see the test above).
    lines = _oversized_lines(keep_line=prefix)
    content = doc("ARTICLE 9 - LONG", *lines)
    base = sec("ARTICLE 9 - LONG", "9.1")
    assert pairs(content) == [
        (f"{base} (part 1/2)", "\n".join(lines[:12])),
        (f"{base} (part 2/2)", "\n".join(lines[12:])),
    ]


def test_split_parts_reassemble_to_original_and_respect_keep_lines():
    lines = []
    for i in range(40):
        lines.append(_filler(i))
        if i % 3 == 0:
            lines.append("GESTURE: " + "g" * 60)
        if i % 5 == 0:
            lines.append("Obs: " + "o" * 60)
    lines[0] = "9.2 " + lines[0][4:]
    original = "\n".join(lines)
    assert len(original) > 2 * MAX_UNIT_CHARS

    chunks = chunk_rules(doc("ARTICLE 9 - LONG", *lines))
    total = len(chunks)
    assert len(original) == 5507
    assert total == math.ceil(len(original) / MAX_UNIT_CHARS) == 4
    for n, chunk in enumerate(chunks, start=1):
        assert chunk.source_section == f"{sec('ARTICLE 9 - LONG', '9.2')} (part {n}/{total})"
        assert not chunk.text.startswith(KEEP_WITH_PREVIOUS)
    assert "\n".join(c.text for c in chunks) == original


# --- end to end ------------------------------------------------------------


def test_end_to_end_synthetic_document():
    content = """\
Sample cover page text that precedes everything.

RULES BOOK
ARTICLE 1 - SAMPLE MAT OFFICIALS
This article describes the officials of a demo event.
1.1 Authority of the Demo Referee
1.1.1 The demo referee has final say on the mat.
GESTURE: Raises one open hand.
VERBAL COMMAND: "Pause"
1.1.2 The demo referee may consult the table.
1 2
1.2 Table officials record every point awarded during the bout and the time remaining on the clock.
ARTICLE 2 - SAMPLE FOULS
2.1 Light Fouls
A) Pulling the opponent's sleeve with the toes.
B) Talking to the table during the bout.
Note: Repeated light fouls add up.
2.2 Severe Fouls
A) Leaving the venue mid-bout.
2.10 Any other conduct the demo referee judges unsporting.

4 5 6
COMPETITION FORMAT MANUAL
ARTICLE 1 - SAMPLE BRACKETS
1.1 Brackets are drawn at random.
2014-2024©INTERNATIONAL BRAZILIAN JIU-JITSU FEDERATION - SAMPLE FOOTER
1.2 This rule is after the end marker and must not appear.
"""
    a1 = sec("RULES BOOK", "ARTICLE 1 - SAMPLE MAT OFFICIALS")
    h11 = sec(a1, "1.1 Authority of the Demo Referee")
    a2 = sec("RULES BOOK", "ARTICLE 2 - SAMPLE FOULS")
    b1 = sec("COMPETITION FORMAT MANUAL", "ARTICLE 1 - SAMPLE BRACKETS")

    assert pairs(content) == [
        (a1, "This article describes the officials of a demo event."),
        (sec(h11, "1.1.1"),
         "1.1.1 The demo referee has final say on the mat.\n"
         "GESTURE: Raises one open hand.\n"
         'VERBAL COMMAND: "Pause"'),
        (sec(h11, "1.1.2"), "1.1.2 The demo referee may consult the table."),
        (sec(a1, "1.2"),
         "1.2 Table officials record every point awarded during the bout "
         "and the time remaining on the clock."),
        (sec(a2, "2.1 Light Fouls", "A)"), "A) Pulling the opponent's sleeve with the toes."),
        (sec(a2, "2.1 Light Fouls", "B)"),
         "B) Talking to the table during the bout.\nNote: Repeated light fouls add up."),
        (sec(a2, "2.2 Severe Fouls", "A)"), "A) Leaving the venue mid-bout."),
        (sec(a2, "2.10"), "2.10 Any other conduct the demo referee judges unsporting."),
        (sec(b1, "1.1"), "1.1 Brackets are drawn at random."),
    ]
