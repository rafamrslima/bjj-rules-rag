"""bjj-ingest: idempotent, all-or-nothing replacement of the corpus.

No live database or Ollama: the connection is a fake that models a single table with
transaction semantics (changes become visible on commit, are discarded on exception),
and embeddings are stubbed.
"""

import json
import shutil
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

from bjj_rules_rag import cli
from bjj_rules_rag.illegal_moves import ILLEGAL_MOVES_PATH, TABLE_SECTION
from bjj_rules_rag.models import Rule
from bjj_rules_rag.repositories.rules_repo import replace_all_rules

RULES_TEXT = """RULES BOOK
ARTICLE 1 – DEMO ARTICLE
1.1 A first demo rule.
1.2 A second demo rule.
ARTICLE 2 – OTHER DEMO
2.1 A third demo rule.
"""
TEXT_CHUNKS = 3
TABLE_CHUNKS = 26


class FakeDB:
    def __init__(self, rows: list[tuple] | None = None) -> None:
        self.rows: list[tuple] = list(rows or [])  # committed state


class FakeCursor:
    def __init__(self, conn: "FakeConn") -> None:
        self.conn = conn

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, sql: str, params: object = None) -> None:
        assert self.conn.pending is not None, "write outside a transaction"
        assert sql.strip() == "DELETE FROM rules"
        self.conn.pending.clear()

    def executemany(self, sql: str, params_seq: list[tuple]) -> None:
        assert self.conn.pending is not None, "write outside a transaction"
        assert "INSERT INTO rules" in sql
        for params in params_seq:
            if self.conn.fail_after is not None and len(self.conn.pending) >= self.conn.fail_after:
                raise RuntimeError("simulated insert failure")
            self.conn.pending.append(params)


class FakeConn:
    def __init__(self, db: FakeDB, fail_after: int | None = None) -> None:
        self.db = db
        self.fail_after = fail_after
        self.pending: list[tuple] | None = None

    @contextmanager
    def transaction(self):
        self.pending = list(self.db.rows)
        try:
            yield
        except BaseException:
            self.pending = None  # rollback
            raise
        self.db.rows, self.pending = self.pending, None  # commit

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)


def _rules(n: int, tag: str = "new") -> list[Rule]:
    return [Rule(f"{tag} text {i}", f"{tag} section {i}", i, [float(i)]) for i in range(n)]


# --- replace_all_rules -------------------------------------------------------------


def test_replace_twice_does_not_duplicate():
    db = FakeDB()
    rules = _rules(5)
    replace_all_rules(FakeConn(db), rules)
    first = list(db.rows)
    replace_all_rules(FakeConn(db), rules)
    assert db.rows == first
    assert len(db.rows) == 5


def test_replace_removes_previous_corpus():
    db = FakeDB()
    replace_all_rules(FakeConn(db), _rules(4, "old"))
    replace_all_rules(FakeConn(db), _rules(2, "new"))
    assert [r[0] for r in db.rows] == ["new text 0", "new text 1"]


def test_failed_insert_rolls_back_and_keeps_previous_corpus():
    db = FakeDB()
    replace_all_rules(FakeConn(db), _rules(4, "old"))
    before = list(db.rows)
    with pytest.raises(RuntimeError, match="simulated"):
        replace_all_rules(FakeConn(db, fail_after=2), _rules(6, "new"))
    assert db.rows == before


def test_empty_corpus_is_refused_without_touching_db():
    conn = MagicMock()
    with pytest.raises(ValueError, match="zero chunks"):
        replace_all_rules(conn, [])
    conn.transaction.assert_not_called()
    conn.cursor.assert_not_called()


def test_delete_then_insert_inside_one_transaction():
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    replace_all_rules(conn, _rules(2))

    conn.transaction.assert_called_once()
    assert conn.transaction.return_value.__enter__.called
    assert conn.transaction.return_value.__exit__.called
    names = [c[0] for c in cur.mock_calls]
    assert names == ["execute", "executemany"]
    assert cur.execute.call_args.args[0].strip() == "DELETE FROM rules"
    rows = cur.executemany.call_args.args[1]
    assert [r[2] for r in rows] == [0, 1]


# --- bjj-ingest end to end (fake DB, stubbed embeddings) ---------------------------


@pytest.fixture
def sources(tmp_path, monkeypatch):
    rules_path = tmp_path / "IBJJF_RULES.txt"
    rules_path.write_text(RULES_TEXT, encoding="utf-8")
    moves_path = tmp_path / "illegal_moves.json"
    shutil.copy(ILLEGAL_MOVES_PATH, moves_path)
    monkeypatch.setattr(cli, "RULES_PATH", rules_path)
    monkeypatch.setattr(cli, "ILLEGAL_MOVES_PATH", moves_path)
    return rules_path, moves_path


@pytest.fixture
def db(monkeypatch):
    db = FakeDB()
    connections: list[FakeConn] = []

    @contextmanager
    def fake_get_connection():
        conn = FakeConn(db)
        connections.append(conn)
        yield conn

    monkeypatch.setattr(cli, "get_connection", fake_get_connection)
    monkeypatch.setattr(cli, "embed_text", lambda text: [float(len(text))])
    db.connections = connections  # type: ignore[attr-defined]
    return db


def test_ingest_twice_yields_identical_corpus(sources, db):
    cli.insert_chunks()
    first = list(db.rows)
    cli.insert_chunks()
    assert db.rows == first
    assert len(db.rows) == TEXT_CHUNKS + TABLE_CHUNKS


def test_ingest_order_is_text_chunks_then_table_rows(sources, db):
    cli.insert_chunks()
    indexes = [r[2] for r in db.rows]
    sections = [r[1] for r in db.rows]
    assert indexes == list(range(TEXT_CHUNKS + TABLE_CHUNKS))
    assert not any(TABLE_SECTION in s for s in sections[:TEXT_CHUNKS])
    assert sections[TEXT_CHUNKS:] == [
        f"{TABLE_SECTION} > row {r}" for r in range(1, TABLE_CHUNKS + 1)
    ]


def _assert_untouched(db, exc_info):
    assert "Nothing was written" in str(exc_info.value.code)
    assert db.connections == []
    assert db.rows == []


def test_ingest_fails_before_db_when_json_missing(sources, db):
    sources[1].unlink()
    with pytest.raises(SystemExit) as exc:
        cli.insert_chunks()
    assert "not found" in str(exc.value.code)
    _assert_untouched(db, exc)


def test_ingest_fails_before_db_when_json_invalid(sources, db):
    _, moves_path = sources
    data = json.loads(moves_path.read_text(encoding="utf-8"))
    data["moves"][0]["illegal_for"] = []  # drops a mark and a column
    moves_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        cli.insert_chunks()
    assert "failed validation" in str(exc.value.code)
    _assert_untouched(db, exc)


def test_ingest_fails_before_db_when_rules_text_missing(sources, db):
    sources[0].unlink()
    with pytest.raises(SystemExit) as exc:
        cli.insert_chunks()
    _assert_untouched(db, exc)


def test_embedding_failure_leaves_db_untouched(sources, db, monkeypatch):
    calls = []

    def flaky_embed(text):
        calls.append(text)
        if len(calls) == 10:
            raise RuntimeError("ollama down")
        return [0.0]

    monkeypatch.setattr(cli, "embed_text", flaky_embed)
    with pytest.raises(RuntimeError, match="ollama down"):
        cli.insert_chunks()
    assert db.connections == []
    assert db.rows == []
