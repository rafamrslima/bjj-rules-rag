"""Loader validation and chunk text generation for the illegal-moves table.

Validation tests run against the committed data file (factual rule data) and mutated
copies of it. Chunk text tests use a small synthetic table.
"""

import copy
import json

import pytest

from bjj_rules_rag.illegal_moves import (
    EXPECTED_ILLEGAL_MARKS,
    EXPECTED_MOVES,
    ILLEGAL_MOVES_PATH,
    NO_GI_COLUMN,
    PLAIN_DIVISIONS,
    TABLE_SECTION,
    Footnote,
    IllegalMove,
    IllegalMovesError,
    IllegalMovesTable,
    load_illegal_moves,
    move_chunk_text,
    parse_illegal_moves,
    table_chunks,
)


@pytest.fixture
def real_data() -> dict:
    return json.loads(ILLEGAL_MOVES_PATH.read_text(encoding="utf-8"))


def _write(tmp_path, data) -> object:
    path = tmp_path / "illegal_moves.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# --- loader validation -------------------------------------------------------------


def test_real_file_loads_and_matches_expected_shape():
    table = load_illegal_moves()
    assert len(table.columns) == 6
    assert len(table.moves) == EXPECTED_MOVES == 26
    assert sum(len(m.illegal_for) for m in table.moves) == EXPECTED_ILLEGAL_MARKS == 100
    assert table.source.startswith("IBJJF Rules Book November 2026 (version 7.0), rule 6.2.3 N")
    for m in table.moves:
        assert sorted([*m.illegal_for, *m.legal_for]) == sorted(table.columns)


def test_real_file_marks_per_row():
    # Illegal marks run from the youngest division rightwards without gaps, so a row's
    # count fixes its divisions. Counts checked against the dots drawn in the v7.0 PDF.
    table = load_illegal_moves()
    assert [len(m.illegal_for) for m in table.moves] == (
        [1] + [2] * 6 + [3] * 5 + [4] * 4 + [5] * 4 + [6] * 6
    )
    for m in table.moves[:20]:
        assert set(m.illegal_for) == set(table.columns[: len(m.illegal_for)]), f"row {m.row}"


def test_columns_end_at_master_8():
    table = load_illegal_moves()
    ranges = [c for c in table.columns if "Master" in c]
    assert len(ranges) == 3
    assert all("Adult to Master 8" in c for c in ranges)
    assert not any("Master 7" in text for text in (*PLAIN_DIVISIONS, *PLAIN_DIVISIONS.values()))


def test_real_file_keeps_row_11_footnote():
    table = load_illegal_moves()
    (footnote,) = [f for f in table.footnotes if 11 in f.rows]
    assert footnote.marker == "**"
    assert "will not be penalized" in footnote.text


def test_wrong_mark_count_is_rejected(real_data, tmp_path):
    # Move one column of row 1 from legal to illegal: coverage stays valid, count is 101.
    move = real_data["moves"][0]
    move["illegal_for"].append(move["legal_for"].pop())
    with pytest.raises(IllegalMovesError, match="expected 100 illegal marks.*found 101"):
        load_illegal_moves(_write(tmp_path, real_data))


def test_missing_column_coverage_is_rejected(real_data, tmp_path):
    dropped = real_data["moves"][4]["legal_for"].pop()
    with pytest.raises(IllegalMovesError, match="row 5 .*columns not covered") as exc:
        load_illegal_moves(_write(tmp_path, real_data))
    assert dropped in str(exc.value)


def test_column_listed_twice_is_rejected(real_data):
    move = real_data["moves"][0]
    # Swap a legal column for a duplicate of the illegal one: mark count is unchanged.
    move["legal_for"][0] = move["illegal_for"][0]
    with pytest.raises(IllegalMovesError, match="listed more than once"):
        parse_illegal_moves(real_data)


def test_unknown_column_is_rejected(real_data):
    real_data["moves"][0]["legal_for"][0] = "Adult (purple belts) No Gi"
    with pytest.raises(IllegalMovesError, match="unknown columns"):
        parse_illegal_moves(real_data)


def test_wrong_move_count_is_rejected(real_data):
    real_data["moves"].pop()
    with pytest.raises(IllegalMovesError, match="expected 26 moves, found 25"):
        parse_illegal_moves(real_data)


def test_footnote_pointing_at_unknown_row_is_rejected(real_data):
    real_data["footnotes"][1]["rows"] = [99]
    with pytest.raises(IllegalMovesError, match="unknown rows"):
        parse_illegal_moves(real_data)


def test_all_problems_reported_together(real_data):
    real_data["columns"].pop()
    real_data["moves"].pop()
    with pytest.raises(IllegalMovesError) as exc:
        parse_illegal_moves(real_data)
    message = str(exc.value)
    assert "expected 6 columns" in message
    assert "expected 26 moves" in message
    assert "illegal marks" in message


@pytest.mark.parametrize("field", ["source", "columns", "moves"])
def test_missing_top_level_field_is_rejected(real_data, field):
    del real_data[field]
    with pytest.raises(IllegalMovesError, match="malformed"):
        parse_illegal_moves(real_data)


def test_missing_file_is_rejected(tmp_path):
    with pytest.raises(IllegalMovesError, match="not found"):
        load_illegal_moves(tmp_path / "nope.json")


def test_invalid_json_is_rejected(tmp_path):
    path = tmp_path / "illegal_moves.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(IllegalMovesError, match="not valid JSON"):
        load_illegal_moves(path)


def test_unmutated_copy_still_passes(real_data):
    # Guards the mutation tests: they fail because of the mutation, not the fixture.
    parse_illegal_moves(copy.deepcopy(real_data))


# --- chunk text --------------------------------------------------------------------

COLS = ("Kids", "Teens", "Adults")


def _table(*moves: IllegalMove, footnotes: tuple[Footnote, ...] = ()) -> IllegalMovesTable:
    return IllegalMovesTable(source="Demo", columns=COLS, moves=moves, footnotes=footnotes)


def test_partial_move_one_sentence_per_division_in_column_order():
    # JSON order is deliberately shuffled; output follows table column order.
    move = IllegalMove(1, "Demo lock", illegal_for=("Teens", "Kids"), legal_for=("Adults",))
    assert move_chunk_text(move, _table(move)) == (
        "Illegal moves table (IBJJF Rules Book, November 2026, rule 6.2.3 N), row 1: Demo lock. "
        "Demo lock is illegal for Kids. Demo lock is illegal for Teens. "
        "Demo lock is legal for Adults."
    )


def test_all_illegal_move():
    move = IllegalMove(2, "Demo slam", illegal_for=COLS, legal_for=())
    assert move_chunk_text(move, _table(move)) == (
        "Illegal moves table (IBJJF Rules Book, November 2026, rule 6.2.3 N), row 2: Demo slam. "
        "Demo slam is illegal for Kids. Demo slam is illegal for Teens. "
        "Demo slam is illegal for Adults."
    )


def test_none_illegal_move():
    move = IllegalMove(3, "Demo hold", illegal_for=(), legal_for=COLS)
    assert move_chunk_text(move, _table(move)) == (
        "Illegal moves table (IBJJF Rules Book, November 2026, rule 6.2.3 N), row 3: Demo hold. "
        "Demo hold is legal for Kids. Demo hold is legal for Teens. "
        "Demo hold is legal for Adults."
    )


def test_footnote_is_appended_and_marker_removed_from_name():
    move = IllegalMove(
        1, "Demo takedown with head outside. (**)", illegal_for=("Kids",), legal_for=COLS[1:]
    )
    footnotes = (
        Footnote("*", (), "Table-wide note."),
        Footnote("**", (1,), "The athlete will not be penalized."),
    )
    text = move_chunk_text(move, _table(move, footnotes=footnotes))
    assert text == (
        "Illegal moves table (IBJJF Rules Book, November 2026, rule 6.2.3 N), row 1: "
        "Demo takedown with head outside. "
        "Demo takedown with head outside is illegal for Kids. "
        "Demo takedown with head outside is legal for Teens. "
        "Demo takedown with head outside is legal for Adults. "
        "Table footnote (**): The athlete will not be penalized."
    )
    # Table-wide footnotes (no rows) are not repeated in every move's chunk.
    assert "Table-wide" not in text


def test_footnote_only_attached_to_its_rows():
    a = IllegalMove(1, "A (**)", illegal_for=("Kids",), legal_for=COLS[1:])
    b = IllegalMove(2, "B", illegal_for=("Kids",), legal_for=COLS[1:])
    table = _table(a, b, footnotes=(Footnote("**", (1,), "Note."),))
    assert "Table footnote" in move_chunk_text(a, table)
    assert "Table footnote" not in move_chunk_text(b, table)


def test_table_chunks_one_per_move_in_row_order_with_table_section():
    moves = tuple(
        IllegalMove(r, f"Move {r}", illegal_for=("Kids",), legal_for=COLS[1:]) for r in (1, 2, 3)
    )
    chunks = table_chunks(_table(*moves))
    assert [c.source_section for c in chunks] == [f"{TABLE_SECTION} > row {r}" for r in (1, 2, 3)]
    assert all(c.text.startswith("Illegal moves table") for c in chunks)


def test_table_section_extends_the_corpus_label_for_rule_6_2_3_n():
    # Must stay consistent with the text chunk that introduces the table.
    assert TABLE_SECTION.startswith(
        "RULES BOOK > ARTICLE 6 – FOULS > 6.2 Technical Penalties > 6.2.3 Severe Foul > N)"
    )


def test_real_table_chunks():
    chunks = table_chunks(load_illegal_moves())
    assert len(chunks) == 26
    heel_hook = chunks[16].text
    assert heel_hook.startswith(
        "Illegal moves table (IBJJF Rules Book, November 2026, rule 6.2.3 N), row 17: Heel hook. "
    )
    assert heel_hook.endswith("Heel hook is legal for Adult brown and black belts in no-gi.")
    single_leg = chunks[10].text
    assert "opponents body is illegal for " in single_leg  # marker stripped from the name
    assert "opponents body. (**)" not in single_leg and "body (**)" not in single_leg
    assert single_leg.endswith(
        "Table footnote (**): Although it is a prohibited technique, "
        "the athlete will not be penalized."
    )


def test_real_chunks_cite_the_november_2026_book():
    for chunk in table_chunks(load_illegal_moves()):
        assert chunk.text.startswith(
            "Illegal moves table (IBJJF Rules Book, November 2026, rule 6.2.3 N), row "
        )
        for outdated in ("6.2.3 M", "June 2024", "Master 7"):
            assert outdated not in chunk.text
        assert "> 6.2.3 Severe Foul > N) >" in chunk.source_section


@pytest.mark.parametrize(
    ("name", "verdict"),
    [
        ("Straight foot lock", "illegal"),  # changed in v7.0
        ("Forearm choke using the sleeve (Ezequiel choke)", "legal"),
    ],
)
def test_adult_white_belt_verdicts(name, verdict):
    (text,) = [
        c.text for c in table_chunks(load_illegal_moves()) if f": {name}. " in c.text
    ]
    division = "athletes 16 and 17 years old (all ranks) and Adult to Master 8 white belts"
    other = "legal" if verdict == "illegal" else "illegal"
    assert f"{name} is {verdict} for {division}." in text
    assert f"{name} is {other} for {division}." not in text


# --- plain-language divisions (Q30: heel hook read as legal in gi) -----------------

GI_BROWN_BLACK = PLAIN_DIVISIONS["Adult to Master 8 (brown & black belts) except Adult No Gi"]
NO_GI_BROWN_BLACK = PLAIN_DIVISIONS[NO_GI_COLUMN]


def _verdicts(text: str) -> dict[str, list[str]]:
    """Map each division named in a chunk to every verdict stated for it."""
    name = text.split(": ", 1)[1].split(". ", 1)[0]
    found: dict[str, list[str]] = {}
    for verdict in ("illegal", "legal"):
        for division in PLAIN_DIVISIONS.values():
            if f"{name} is {verdict} for {division}." in text:
                found.setdefault(division, []).append(verdict)
    return found


@pytest.mark.parametrize("row", [17, 19])  # heel hook, knee reaping
def test_no_gi_only_rows_state_illegal_in_gi_for_adult_brown_and_black(row):
    table = load_illegal_moves()
    text = table_chunks(table)[row - 1].text
    assert GI_BROWN_BLACK.startswith("Adult to Master 8 brown and black belts in gi")
    name = text.split(": ", 1)[1].split(". ", 1)[0]
    assert f"{name} is illegal for {GI_BROWN_BLACK}." in text
    assert f"{name} is legal for {NO_GI_BROWN_BLACK}." in text
    assert _verdicts(text)[GI_BROWN_BLACK] == ["illegal"]


def test_calf_slicer_states_legal_in_gi_for_adult_brown_and_black():
    # Regression: the model answered that the calf slicer is illegal in gi, taking the
    # verdict from other retrieved rows; every verdict now names its own move.
    text = table_chunks(load_illegal_moves())[13].text
    assert f"Calf slicer is legal for {GI_BROWN_BLACK}." in text
    assert f"is illegal for {GI_BROWN_BLACK}" not in text


def test_every_chunk_states_each_division_once_with_its_move_name():
    table = load_illegal_moves()
    for move, chunk in zip(table.moves, table_chunks(table), strict=True):
        found = _verdicts(chunk.text)
        where = f"row {move.row}"
        assert set(found) == set(PLAIN_DIVISIONS.values()), f"{where}: divisions not all named"
        for column in table.columns:
            expected = "illegal" if column in move.illegal_for else "legal"
            assert found[PLAIN_DIVISIONS[column]] == [expected], f"{where}: {column}"
        # No bare, move-less lists that could be read as another row's verdict.
        assert "illegal for:" not in chunk.text and "legal for:" not in chunk.text


def test_plain_division_names_have_no_negation():
    for name in PLAIN_DIVISIONS.values():
        assert "except" not in name.lower()
        assert " not " not in f" {name.lower()} "


def test_column_without_plain_name_is_rejected(real_data):
    old = real_data["columns"][5]
    real_data["columns"][5] = "Adult (brown & black belts) NoGi"
    for m in real_data["moves"]:
        for side in ("illegal_for", "legal_for"):
            m[side] = [real_data["columns"][5] if c == old else c for c in m[side]]
    with pytest.raises(IllegalMovesError, match="without a plain-language name"):
        parse_illegal_moves(real_data)
