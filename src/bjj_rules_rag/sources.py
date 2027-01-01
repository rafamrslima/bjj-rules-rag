"""Display of an answer's sources: turn the model's citations into full section paths.

The model cites the numbered excerpts it was given in two styles, often mixed: the
excerpt marker ("[3]") and the rule number ("8.1.7", "6.2.3 N, row 17"). Both are
resolved here against the sections of the retrieved chunks; nothing is looked up
elsewhere, and a citation that matches no retrieved chunk is reported as such.
"""

import re
from dataclasses import dataclass

REFUSAL = "I do not know based on the context provided."

_SOURCES_LABEL_RE = re.compile(r"[*_#]*\bSources?[*_]*:[*_]*")
_MARKER_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_BARE_MARKERS_RE = re.compile(r"[\s,*-]*\d+(?:[\s,*-]+\d+)*[\s,]*")
# A rule reference, as written in section labels and by the model:
# "4.1.1", "6.2.1 G", "6.2.3 Severe Foul > N) (part 1/4)", "6.2.3 N, rows 14 and 15".
_RULE_RE = re.compile(
    r"(?<![\d.])"
    r"(?:\d+(?:\.\d+)+[^>,;\n]*>[ ]*(?=\d+\.\d))*"  # parent headings of a full path
    r"(?P<number>\d+(?:\.\d+)+)"
    r"(?:(?:[^>,;\[\]\n]*>[ ]*|[ ]+)(?P<letter>[A-Z])(?![\w'’])"
    r"(?!\)?[ ]+(?!rows?\b|part\b|and\b)[a-z])\)?)?"
    r"(?:[ ,>]*(?:TABLE[^>\n]*>[ ]*)?rows?[ ]+"
    r"(?P<rows>\d+(?:(?:[ ]*,[ ]*(?:and[ ]+)?|[ ]+and[ ]+)\d+\b(?!\.\d))*))?"
    r"(?:[ ,]*\(?part[ ]+(?P<part>\d+)/\d+\)?)?"
    # An article on its own (its introduction), not as the parent of a cited rule.
    r"|\b(?:ARTICLE|Article)[ ]+(?P<article>\d+)\b(?![^\n]*>[ ]*\d+\.\d)"
)


@dataclass(frozen=True)
class _Rule:
    number: str
    letter: str | None
    rows: tuple[int, ...]
    part: str | None


@dataclass(frozen=True)
class _Citation:
    text: str
    target: int | _Rule  # an excerpt marker, or a rule reference


def format_answer(response: str, sections: list[str]) -> str:
    """Return `response` with its Sources line replaced by one line per cited section.

    `sections` holds the source_section of each retrieved chunk, in the order the
    chunks were numbered for the model, so marker [n] is `sections[n - 1]`. Sections
    are listed by first citation. An answer that cites nothing gets no Sources block.
    """
    body, block = _split_sources(response)
    if body == REFUSAL:
        return body

    in_block = _block_citations(block)
    citations = _body_citations(body) + in_block
    marked = {c.target for c in citations if isinstance(c.target, int)}
    rules = [_parse_section(s) for s in sections]

    markers_by_section: dict[str, list[int]] = {}
    unmatched: list[str] = []
    for citation in citations:
        markers = _resolve(citation.target, rules, marked)
        for n in markers:
            known = markers_by_section.setdefault(sections[n - 1], [])
            if n not in known:
                known.append(n)
        if not markers and citation in in_block and citation.text not in unmatched:
            unmatched.append(citation.text)

    lines = [
        f"{', '.join(f'[{n}]' for n in markers)} {section}"
        for section, markers in markers_by_section.items()
    ]
    if unmatched:
        lines.append(f"Cited but not among the retrieved sections: {', '.join(unmatched)}")
    return "\n".join([body, "", "Sources:", *lines]) if lines else body


def _split_sources(response: str) -> tuple[str, str]:
    """Split off the model's own closing 'Sources:' line(s)."""
    labels = list(_SOURCES_LABEL_RE.finditer(response))
    if not labels:
        return response.strip(), ""
    return response[: labels[-1].start()].strip(), response[labels[-1].end() :].strip()


def _body_citations(body: str) -> list[_Citation]:
    """Citations in the running text. A bare number there may be a measurement ("1.5 cm"),
    so a rule number counts only inside parentheses or right after the word "rule"."""
    return [
        c for start, c in _find_citations(body) if isinstance(c.target, int) or _cites(body, start)
    ]


def _cites(body: str, start: int) -> bool:
    before = body[body.rfind("\n", 0, start) + 1 : start]
    return before.count("(") > before.count(")") or bool(re.search(r"\b[Rr]ules? $", before))


def _block_citations(block: str) -> list[_Citation]:
    if _BARE_MARKERS_RE.fullmatch(block):  # "Sources: 2, 4"
        return [_Citation(f"[{n}]", int(n)) for n in re.findall(r"\d+", block)]
    return [c for _, c in _find_citations(block)]


def _find_citations(text: str) -> list[tuple[int, _Citation]]:
    """Every marker and rule reference in `text` with its position, in reading order."""
    found = [
        (m.start(), _Citation(f"[{n}]", int(n)))
        for m in _MARKER_RE.finditer(text)
        for n in re.findall(r"\d+", m.group(1))
    ]
    found += [
        (m.start(), _Citation(m.group().strip(), _to_rule(m)))
        for m in _RULE_RE.finditer(text)
    ]
    return sorted(found, key=lambda item: item[0])


def _to_rule(match: re.Match[str]) -> _Rule:
    rows = tuple(int(r) for r in re.findall(r"\d+", match["rows"] or ""))
    return _Rule(match["number"] or match["article"], match["letter"], rows, match["part"])


def _parse_section(section: str) -> _Rule | None:
    matches = list(_RULE_RE.finditer(section))
    return _to_rule(matches[-1]) if matches else None


def _resolve(target: int | _Rule, rules: list[_Rule | None], marked: set[int]) -> list[int]:
    """The 1-based markers of the retrieved chunks a citation refers to."""
    if isinstance(target, int):
        return [target] if 1 <= target <= len(rules) else []

    covered = [(n, r) for n, r in enumerate(rules, start=1) if r and _covers(target, r)]
    # "6.2.3 N" covers every table row; if the answer also marks some of them, it means those.
    if chosen := [n for n, _ in covered if n in marked]:
        return chosen
    if target.rows:
        covered.sort(key=lambda item: target.rows.index(item[1].rows[0]))
    exact = [
        n
        for n, r in covered
        if (r.number, r.letter, bool(r.rows)) == (target.number, target.letter, bool(target.rows))
    ]
    return exact or [n for n, _ in covered]


def _covers(cited: _Rule, rule: _Rule) -> bool:
    """Whether `rule` is the cited rule or sits below it."""
    if cited.number != rule.number:
        below = rule.number.startswith(f"{cited.number}.")
        return below and not (cited.letter or cited.rows or cited.part)
    return (
        cited.letter in (None, rule.letter)
        and (not cited.rows or (bool(rule.rows) and rule.rows[0] in cited.rows))
        and cited.part in (None, rule.part)
    )
