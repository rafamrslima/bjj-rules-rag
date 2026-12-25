"""Import-time side-effect checks.

Each check runs in a fresh interpreter so module-level state (os.environ reads,
cached clients) can't leak between tests or from the developer's shell. Inside
the child process:

- python-dotenv's load_dotenv is disabled, so the repo's local .env file can't
  supply DATABASE_URL / OLLAMA_API_EMBEDDING / OPENAI_API_KEY and hide a problem;
- socket connections raise, so any attempt to reach Postgres or Ollama fails loudly;
- openai.OpenAI is replaced by a class that fails if instantiated;
- sentence_transformers is replaced by a stub so torch isn't imported (it takes
  several seconds and isn't relevant to these checks).
"""

import os
import subprocess
import sys
import textwrap

import pytest

EXTERNAL_ENV_VARS = ("OPENAI_API_KEY", "DATABASE_URL", "OLLAMA_API_EMBEDDING")

PRELUDE = textwrap.dedent(
    """
    import socket, sys, types

    import dotenv
    dotenv.load_dotenv = lambda *args, **kwargs: False

    def _no_network(*args, **kwargs):
        raise AssertionError("network access during import")
    socket.socket.connect = _no_network
    socket.create_connection = _no_network

    import openai
    class _ForbiddenOpenAI:
        def __init__(self, *args, **kwargs):
            raise AssertionError("OpenAI client instantiated")
    openai.OpenAI = _ForbiddenOpenAI

    _st = types.ModuleType("sentence_transformers")
    class _StubCrossEncoder:
        def __init__(self, *args, **kwargs):
            raise AssertionError("CrossEncoder loaded during import")
    _st.CrossEncoder = _StubCrossEncoder
    sys.modules["sentence_transformers"] = _st
    """
)


def run_in_clean_process(code: str, tmp_path, extra_env: dict[str, str] | None = None):
    env = {k: v for k, v in os.environ.items() if k not in EXTERNAL_ENV_VARS}
    env.update(extra_env or {})
    return subprocess.run(
        [sys.executable, "-c", PRELUDE + textwrap.dedent(code)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def assert_ok(result):
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"


def test_import_package_without_external_config(tmp_path):
    assert_ok(run_in_clean_process("import bjj_rules_rag", tmp_path))


@pytest.mark.xfail(
    strict=True,
    reason=(
        "BUG: db.py reads os.environ['DATABASE_URL'] and ollama_embed.py reads "
        "os.environ['OLLAMA_API_EMBEDDING'] at import time, so importing app/cli "
        "raises KeyError without them. Remove this marker once fixed."
    ),
)
@pytest.mark.parametrize("module", ["bjj_rules_rag.app", "bjj_rules_rag.cli"])
def test_import_without_external_config(module, tmp_path):
    assert_ok(run_in_clean_process(f"import {module}", tmp_path))


def test_import_does_not_create_openai_client_or_touch_network(tmp_path):
    # Dummy values get past the import-time env reads above; the point here is
    # that nothing connects anywhere or builds an OpenAI client during import.
    dummy = {"DATABASE_URL": "postgresql://invalid", "OLLAMA_API_EMBEDDING": "http://invalid"}
    code = """
        import bjj_rules_rag
        import bjj_rules_rag.app as app
        import bjj_rules_rag.cli
        assert app._client is None, app._client
    """
    assert_ok(run_in_clean_process(code, tmp_path, dummy))


def test_get_client_creates_client_once_on_first_call(tmp_path):
    dummy = {"DATABASE_URL": "postgresql://invalid", "OLLAMA_API_EMBEDDING": "http://invalid"}
    code = """
        import bjj_rules_rag.app as app

        created = []
        class FakeOpenAI:
            def __init__(self, *args, **kwargs):
                created.append(self)
        app.OpenAI = FakeOpenAI

        assert app._client is None
        first = app.get_client()
        second = app.get_client()
        assert first is second
        assert len(created) == 1
    """
    assert_ok(run_in_clean_process(code, tmp_path, dummy))
