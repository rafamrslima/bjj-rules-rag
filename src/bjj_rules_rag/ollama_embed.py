import os

import httpx
from dotenv import load_dotenv

load_dotenv()

OLLAMA_MODEL = "nomic-embed-text"

def embed_text(text: str) -> list[float]:
    # Read at call time so importing the package does not require the variable.
    response = httpx.post(
        os.environ["OLLAMA_API_EMBEDDING"],
        json={"model": OLLAMA_MODEL, "prompt": text},
        timeout=30.0,
    )
    response.raise_for_status()
    return response.json()["embedding"]
