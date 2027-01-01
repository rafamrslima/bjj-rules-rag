"""The IBJJF illegal-moves table (Rules Book November 2026, 6.2.3 N) as structured data.

The rulebook PDF marks legality with red dots in a 26-move x 6-division matrix. Those
marks do not survive text extraction, so the matrix was transcribed by hand into
`data/illegal_moves.json`. This module loads that file, validates it strictly (a broken
matrix must never be ingested), and turns each move into one self-contained chunk.

JSON schema:
    source:    str              where the table comes from
    notes:     list[str]        transcriber notes (kept in the file, not ingested)
    footnotes: list[{marker, rows, text}]
                                table footnotes; `rows` lists the move rows the footnote
                                applies to, and an empty list means the whole table
    columns:   list[str]        the 6 age/belt divisions, in table order
    moves:     list[{row, move, illegal_for, legal_for}]
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bjj_rules_rag.models import RuleChunk

ILLEGAL_MOVES_PATH = Path(__file__).resolve().parents[2] / "data" / "illegal_moves.json"

EXPECTED_COLUMNS = 6
EXPECTED_MOVES = 26
EXPECTED_ILLEGAL_MARKS = 100

# Same labels as the text chunks of rule 6.2.3 N), which introduces the table.
TABLE_SECTION = (
    "RULES BOOK > ARTICLE 6 – FOULS > 6.2 Technical Penalties > 6.2.3 Severe Foul > N) "
    "> TABLE: Technical Fouls – Illegal Moves"
)
CHUNK_PREFIX = "Illegal moves table (IBJJF Rules Book, November 2026, rule 6.2.3 N)"

# Plain-language names for the table's column labels, used in chunk text. The rulebook
# label "... (brown & black belts) except Adult No Gi" defines the gi division by
# negation, and "brown & black belts" then appears on both the illegal and the legal
# side of a row; the model has read that as permission (heel hook in gi). These names
# state every division positively. The JSON keeps the rulebook labels unchanged.
NO_GI_COLUMN = "Adult (brown & black belts) No Gi"
PLAIN_DIVISIONS = {
    "4 to 12 years old": "athletes 4 to 12 years old",
    "13 to 15 years old": "athletes 13 to 15 years old",
    "16 & 17 years old (all ranks) and white belts (Adult to Master 8)": (
        "athletes 16 and 17 years old (all ranks) and Adult to Master 8 white belts"
    ),
    "Adult to Master 8 (blue & purple belts)": "Adult to Master 8 blue and purple belts",
    "Adult to Master 8 (brown & black belts) except Adult No Gi": (
        "Adult to Master 8 brown and black belts in gi, and Master brown and black belts in no-gi"
    ),
    NO_GI_COLUMN: "Adult brown and black belts in no-gi",
}


class IllegalMovesError(ValueError):
    """The illegal-moves data file is missing, malformed or fails validation."""


@dataclass(frozen=True)
class Footnote:
    marker: str
    rows: tuple[int, ...]  # empty: applies to the whole table
    text: str


@dataclass(frozen=True)
class IllegalMove:
    row: int
    move: str
    illegal_for: tuple[str, ...]
    legal_for: tuple[str, ...]


@dataclass(frozen=True)
class IllegalMovesTable:
    source: str
    columns: tuple[str, ...]
    moves: tuple[IllegalMove, ...]
    footnotes: tuple[Footnote, ...] = ()


def load_illegal_moves(path: Path = ILLEGAL_MOVES_PATH) -> IllegalMovesTable:
    """Read and validate the data file. Raises IllegalMovesError on any problem."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise IllegalMovesError(f"illegal-moves data file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise IllegalMovesError(f"{path} is not valid JSON: {exc}") from exc
    return parse_illegal_moves(data)


def parse_illegal_moves(
    data: Any,
    *,
    expected_columns: int = EXPECTED_COLUMNS,
    expected_moves: int = EXPECTED_MOVES,
    expected_marks: int = EXPECTED_ILLEGAL_MARKS,
) -> IllegalMovesTable:
    """Build a table from decoded JSON and validate it, reporting every problem at once.

    The expected counts default to the real IBJJF table; tests pass smaller values to
    validate synthetic fixtures.
    """
    try:
        table = IllegalMovesTable(
            source=_require_str(data["source"], "source"),
            columns=tuple(_require_str(c, "columns[]") for c in data["columns"]),
            moves=tuple(
                IllegalMove(
                    row=int(m["row"]),
                    move=_require_str(m["move"], "moves[].move"),
                    illegal_for=tuple(m["illegal_for"]),
                    legal_for=tuple(m["legal_for"]),
                )
                for m in data["moves"]
            ),
            footnotes=tuple(
                Footnote(
                    marker=_require_str(f["marker"], "footnotes[].marker"),
                    rows=tuple(int(r) for r in f["rows"]),
                    text=_require_str(f["text"], "footnotes[].text"),
                )
                for f in data.get("footnotes", [])
            ),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise IllegalMovesError(f"malformed illegal-moves data: {exc!r}") from exc

    errors = validate(table, expected_columns, expected_moves, expected_marks)
    if errors:
        raise IllegalMovesError(
            "illegal-moves table failed validation:\n" + "\n".join(f"- {e}" for e in errors)
        )
    return table


def validate(
    table: IllegalMovesTable,
    expected_columns: int = EXPECTED_COLUMNS,
    expected_moves: int = EXPECTED_MOVES,
    expected_marks: int = EXPECTED_ILLEGAL_MARKS,
) -> list[str]:
    """Return a list of problems with the table; empty means valid."""
    errors: list[str] = []
    if not table.source.strip():
        errors.append("source is empty")

    columns = set(table.columns)
    if len(table.columns) != expected_columns:
        errors.append(f"expected {expected_columns} columns, found {len(table.columns)}")
    if len(columns) != len(table.columns):
        errors.append("columns contain duplicates")
    if unnamed := [c for c in table.columns if c not in PLAIN_DIVISIONS]:
        errors.append(f"columns without a plain-language name in PLAIN_DIVISIONS: {unnamed}")

    if len(table.moves) != expected_moves:
        errors.append(f"expected {expected_moves} moves, found {len(table.moves)}")
    rows = [m.row for m in table.moves]
    if rows != list(range(1, len(table.moves) + 1)):
        errors.append(f"move rows must be 1..{len(table.moves)} in order, found {rows}")

    for m in table.moves:
        where = f"row {m.row} ({m.move!r})"
        marks = [*m.illegal_for, *m.legal_for]
        unknown = sorted(set(marks) - columns)
        missing = [c for c in table.columns if c not in marks]
        repeated = sorted({c for c in marks if marks.count(c) > 1})
        if unknown:
            errors.append(f"{where}: unknown columns {unknown}")
        if missing:
            errors.append(f"{where}: columns not covered {missing}")
        if repeated:
            errors.append(f"{where}: columns listed more than once {repeated}")

    total_marks = sum(len(m.illegal_for) for m in table.moves)
    if total_marks != expected_marks:
        errors.append(f"expected {expected_marks} illegal marks in total, found {total_marks}")

    valid_rows = set(rows)
    markers = [f.marker for f in table.footnotes]
    if len(set(markers)) != len(markers):
        errors.append("footnote markers contain duplicates")
    for f in table.footnotes:
        if bad := sorted(set(f.rows) - valid_rows):
            errors.append(f"footnote {f.marker!r} refers to unknown rows {bad}")
        for r in f.rows:
            move = next((m for m in table.moves if m.row == r), None)
            if move is not None and _marker_tag(f.marker) not in move.move:
                errors.append(f"footnote {f.marker!r} lists row {r}, whose name lacks the marker")
    return errors


def table_chunks(table: IllegalMovesTable) -> list[RuleChunk]:
    """One chunk per move, in table row order."""
    return [
        RuleChunk(
            text=move_chunk_text(move, table),
            source_section=f"{TABLE_SECTION} > row {move.row}",
        )
        for move in table.moves
    ]


def move_chunk_text(move: IllegalMove, table: IllegalMovesTable) -> str:
    """Self-contained sentences stating, per division, whether a move is illegal or legal.

    One sentence per division, in table column order (whatever order the JSON uses),
    each naming the move and using the division's plain-language name (PLAIN_DIVISIONS;
    unknown labels are used as-is). Several move chunks reach the generator together and
    share division names; a bare list ("illegal for: A; B") was read as another move's
    verdict, while "<move> is legal for <division>" carries the move with the verdict.
    """
    footnotes = [f for f in table.footnotes if move.row in f.rows]
    name = move.move
    for f in footnotes:
        name = name.replace(_marker_tag(f.marker), "")
    name = name.strip().rstrip(".")

    text = f"{CHUNK_PREFIX}, row {move.row}: {name}."
    for column in table.columns:
        verdict = "illegal" if column in move.illegal_for else "legal"
        text += f" {name} is {verdict} for {PLAIN_DIVISIONS.get(column, column)}."

    for f in footnotes:
        text += f" Table footnote ({f.marker}): {f.text}"
    return text


def _marker_tag(marker: str) -> str:
    return f"({marker})"


def _require_str(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a string, got {type(value).__name__}")
    return value
