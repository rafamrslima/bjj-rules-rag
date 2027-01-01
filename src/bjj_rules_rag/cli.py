import sys
from pathlib import Path

from bjj_rules_rag.app import RULES_PATH, user_query
from bjj_rules_rag.chunking import chunk_rules, format_for_embedding
from bjj_rules_rag.db import get_connection
from bjj_rules_rag.illegal_moves import (
    ILLEGAL_MOVES_PATH,
    IllegalMovesError,
    load_illegal_moves,
    table_chunks,
)
from bjj_rules_rag.models import Rule, RuleChunk
from bjj_rules_rag.ollama_embed import embed_text
from bjj_rules_rag.repositories.rules_repo import replace_all_rules
from bjj_rules_rag.sources import format_answer


def ask() -> None:
    if len(sys.argv) < 2:
        print('Usage: bjj-ask "your question"')
        sys.exit(1)
    result = user_query(" ".join(sys.argv[1:]))
    print(format_answer(result["response"], result["retrieved_sections"]))


def build_corpus(
    rules_path: Path | None = None, illegal_moves_path: Path | None = None
) -> list[RuleChunk]:
    """Read both sources and return the full corpus in its fixed order.

    Order (and therefore chunk_index): the rulebook text chunks in document order,
    then the illegal-moves table chunks in row order (1..26). Raises before anything
    is embedded or written if either source is missing or the table fails validation.
    """
    rules_path = rules_path or RULES_PATH
    table = load_illegal_moves(illegal_moves_path or ILLEGAL_MOVES_PATH)
    try:
        content = rules_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"rules text not found: {rules_path}") from exc
    text_chunks = chunk_rules(content)
    if not text_chunks:
        raise ValueError(f"no chunks parsed from {rules_path}")
    return text_chunks + table_chunks(table)


def embed_corpus(chunks: list[RuleChunk]) -> list[Rule]:
    rules: list[Rule] = []
    for idx, chunk in enumerate(chunks):
        rules.append(
            Rule(
                chunk_text=chunk.text,
                source_section=chunk.source_section,
                chunk_index=idx,
                embedding=embed_text(format_for_embedding(chunk)),
            )
        )
        print(f"[{idx + 1}/{len(chunks)}] {chunk.source_section}")
    return rules


def insert_chunks() -> None:
    """bjj-ingest: rebuild the whole corpus (rulebook text + illegal-moves table).

    Safe to re-run: all chunks are embedded first, then the table is replaced in one
    transaction, so a failure at any point leaves the previous corpus untouched.
    """
    try:
        chunks = build_corpus()
    except (IllegalMovesError, FileNotFoundError, ValueError) as exc:
        sys.exit(f"bjj-ingest: {exc}\nNothing was written to the database.")

    rules = embed_corpus(chunks)
    with get_connection() as conn:
        replace_all_rules(conn, rules)
    print(f"Replaced corpus with {len(rules)} chunks.")
