"""bjj-ask output: the Sources block lists the stored section of every cited chunk.

Synthetic sections and answers only; no database, Ollama or OpenAI.
"""

import sys
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from bjj_rules_rag import app, cli
from bjj_rules_rag.models import RuleMatch
from bjj_rules_rag.sources import format_answer

DEMO = "DEMO BOOK > ARTICLE 1 – DEMO"
FOUL = f"{DEMO} > 1.3 Demo Foul"
TABLE = f"{FOUL} > N) > TABLE: Demo Moves"
REFUSAL = "I do not know based on the context provided."


def test_cited_sections_are_listed_in_citation_order() -> None:
    sections = [f"{DEMO} > 1.1", f"{DEMO} > 1.2", f"{TABLE} > row 8"]
    assert format_answer("First [3]. Then [1].\n\nSources: [1], [3]", sections) == (
        f"First [3]. Then [1].\n\nSources:\n[3] {TABLE} > row 8\n[1] {DEMO} > 1.1"
    )


def test_marker_only_in_the_sources_line_is_resolved() -> None:
    sections = [f"{DEMO} > 1.1", f"{DEMO} > 1.2"]
    assert format_answer("A claim (1.2).\n\nSources: [2]", sections) == (
        f"A claim (1.2).\n\nSources:\n[2] {DEMO} > 1.2"
    )


def test_identical_sections_collapse_to_one_line_keeping_every_marker() -> None:
    sections = [f"{DEMO} > 1.1", f"{DEMO} > 1.2", f"{DEMO} > 1.1"]
    assert format_answer("One [1]. Two [2]. Three [3]. Again [1].", sections) == (
        "One [1]. Two [2]. Three [3]. Again [1].\n\n"
        f"Sources:\n[1], [3] {DEMO} > 1.1\n[2] {DEMO} > 1.2"
    )


@pytest.mark.parametrize(
    "sources_line", ["", "\n\nSources:", "\n\nSources: None", "\n\nSources: [1]"]
)
def test_refusal_prints_no_block(sources_line: str) -> None:
    assert format_answer(REFUSAL + sources_line, [f"{DEMO} > 1.1"]) == REFUSAL


def test_answer_without_citations_prints_no_block() -> None:
    assert format_answer("No rule covers it.\n\nSources: None relevant.", [f"{DEMO} > 1.1"]) == (
        "No rule covers it."
    )


SECTIONS = [
    f"{DEMO} > 1.1 Heading > 1.1.1",  # 1
    f"{DEMO} > 1.1 Heading > 1.1.10",  # 2
    f"{DEMO} > 1.2",  # 3
    f"{DEMO} > 1.2 > 1.2.1",  # 4
    f"{FOUL} > A)",  # 5
    f"{FOUL} > N) (part 1/2)",  # 6
    f"{FOUL} > N) (part 2/2)",  # 7
    f"{TABLE} > row 1",  # 8
    f"{TABLE} > row 17",  # 9
    "OTHER BOOK > ARTICLE 1 – OTHER > 1.4",  # 10
    "OTHER BOOK > ARTICLE 2 – INTRO",  # 11
]


@pytest.mark.parametrize(
    ("citation", "expected"),
    [
        ("1.1.1", [1]),  # not 1.1.10
        ("1.1 Heading > 1.1.1", [1]),  # the heading is only its path
        ("1.2", [3]),  # the rule itself wins over its children
        ("1.1", [1, 2]),  # a heading stands for its retrieved children
        ("1.3 A", [5]),
        ("1.3 Demo Foul > A)", [5]),
        ("1.3 N", [6, 7]),
        ("1.3 Demo Foul > N) (part 2/2)", [7]),
        ("1.3 N, row 17", [9]),
        ("1.3 N, rows 17 and 1", [9, 8]),
        ("1.3 N, row 1, 1.4", [8, 10]),
        (f"{TABLE} > row 17", [9]),
        ("ARTICLE 2 – INTRO", [11]),  # an article's introduction has no rule number
        ("- 1.4\n- 1.2", [10, 3]),
        ("[10, 3]", [10, 3]),
        ("2, 4", [2, 4]),
    ],
)
def test_citation_styles_resolve_to_retrieved_chunks(citation: str, expected: list[int]) -> None:
    lines = [f"[{n}] {SECTIONS[n - 1]}" for n in expected]
    assert format_answer(f"A claim.\n\nSources: {citation}", SECTIONS) == "\n".join(
        ["A claim.", "", "Sources:", *lines]
    )


def test_rule_number_in_the_text_sets_the_order() -> None:
    output = format_answer("B (1.4). A (rule 1.1.1).\n\nSources:\n- 1.1.1\n- 1.4", SECTIONS)
    assert output.splitlines()[-2:] == [f"[10] {SECTIONS[9]}", f"[1] {SECTIONS[0]}"]


def test_marker_settles_which_chunk_a_broad_rule_number_means() -> None:
    output = format_answer("A claim (1.3 N).\n\nSources: [9]", SECTIONS)
    assert output == f"A claim (1.3 N).\n\nSources:\n[9] {SECTIONS[8]}"


def test_plain_numbers_in_the_text_are_not_citations() -> None:
    output = format_answer("At most 1.2 cm wide (1.4).", SECTIONS)
    assert output == f"At most 1.2 cm wide (1.4).\n\nSources:\n[10] {SECTIONS[9]}"


def test_source_matching_no_retrieved_chunk_is_reported_not_dropped() -> None:
    output = format_answer("A claim.\n\nSources: 1.4, 9.9, [42]", SECTIONS)
    assert output == (
        f"A claim.\n\nSources:\n[10] {SECTIONS[9]}\n"
        "Cited but not among the retrieved sections: 9.9, [42]"
    )


def test_ask_prints_sections_and_leaves_the_raw_response_alone(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = "A claim (1.2).\n\nSources: [2]"
    matches = [
        RuleMatch(id=i, chunk_text=f"text {i}", source_section=s, chunk_index=i, distance=0.1)
        for i, s in enumerate([f"{DEMO} > 1.1", f"{DEMO} > 1.2"])
    ]
    client = MagicMock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=raw))]
    )
    monkeypatch.setattr(app, "embed_text", lambda text: [0.0])
    monkeypatch.setattr(app, "get_connection", lambda: nullcontext())
    monkeypatch.setattr(app, "search_rule", lambda conn, vector, top_k: matches)
    monkeypatch.setattr(app, "rerank_matches", lambda query, found, top_n: found)
    monkeypatch.setattr(app, "get_client", lambda: client)

    # The evaluation scores this text, so it must stay exactly what the model wrote.
    assert app.user_query("q")["response"] == raw

    monkeypatch.setattr(sys, "argv", ["bjj-ask", "q"])
    cli.ask()
    assert capsys.readouterr().out == f"A claim (1.2).\n\nSources:\n[2] {DEMO} > 1.2\n"
