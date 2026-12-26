import psycopg

from bjj_rules_rag.models import Rule, RuleMatch


def insert_rule(conn: psycopg.Connection, rule: Rule) -> int:
    """Insert a rule chunk and return the id assigned by the database."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO rules (chunk_text, source_section, chunk_index, embedding)
            VALUES (%s, %s, %s, %s)
            RETURNING id
            """,
            (rule.chunk_text, rule.source_section, rule.chunk_index, rule.embedding),
        )
        row = cur.fetchone()
        assert row is not None
        return row[0]


def replace_all_rules(conn: psycopg.Connection, rules: list[Rule]) -> None:
    """Replace the whole corpus with `rules` in a single transaction.

    The table holds exactly one corpus (one ruleset version), so a re-ingest deletes
    every row and inserts the fresh set. Both steps run in one transaction: if any
    insert fails, the delete is rolled back and the previous corpus stays intact, and
    concurrent readers keep seeing the old rows until the commit.
    """
    if not rules:
        raise ValueError("refusing to replace the corpus with zero chunks")
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM rules")
        cur.executemany(
            """
            INSERT INTO rules (chunk_text, source_section, chunk_index, embedding)
            VALUES (%s, %s, %s, %s)
            """,
            [(r.chunk_text, r.source_section, r.chunk_index, r.embedding) for r in rules],
        )


def search_rule(conn: psycopg.Connection, vector: list[float], top_k: int = 10) -> list[RuleMatch]:
    """Return the `top_k` chunks closest to `vector` by cosine distance."""
    with conn.cursor() as cur:
        # A plain list is sent as double precision[]; the cast makes `<=>` resolve to
        # pgvector's cosine-distance operator, which the HNSW index accelerates.
        cur.execute(
            """
            SELECT id, chunk_text, source_section, chunk_index,
                   embedding <=> %(vector)s::vector AS distance
            FROM rules
            ORDER BY embedding <=> %(vector)s::vector
            LIMIT %(top_k)s
            """,
            {"vector": vector, "top_k": top_k},
        )
        return [RuleMatch(*row) for row in cur.fetchall()]
