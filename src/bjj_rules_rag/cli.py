import sys

from bjj_rules_rag.app import RULES_PATH, user_query
from bjj_rules_rag.chunking import chunk_rules, format_for_embedding
from bjj_rules_rag.db import get_connection
from bjj_rules_rag.models import Rule, RuleChunk
from bjj_rules_rag.ollama_embed import embed_text
from bjj_rules_rag.repositories.rules_repo import insert_rule


def ask() -> None:
    if len(sys.argv) < 2:
        print('Usage: bjj-ask "your question"')
        sys.exit(1)
    print(user_query(" ".join(sys.argv[1:]))["response"])

def insert_chunks() -> None:
    content = RULES_PATH.read_text(encoding="utf-8")
    chunks: list[RuleChunk] = chunk_rules(content)

    with get_connection() as conn:
        for idx, chunk in enumerate(chunks):
            embedding = embed_text(format_for_embedding(chunk))
            rule = Rule(
                chunk_text=chunk.text,
                source_section=chunk.source_section,
                chunk_index=idx,
                embedding=embedding,
            )
            insert_rule(conn, rule)
            print(f"[{idx + 1}/{len(chunks)}] {chunk.source_section}")
