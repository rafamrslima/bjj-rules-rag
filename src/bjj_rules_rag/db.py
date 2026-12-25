import os
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector

load_dotenv()


@contextmanager
def get_connection() -> Iterator[psycopg.Connection]:
    """Open a connection to the rules database.

    Registers the pgvector type adapter so `list[float]` values can be
    sent and read back as `vector` columns directly. DATABASE_URL is read here,
    not at import time, so importing the package does not require it.
    """
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        register_vector(conn)
        yield conn
