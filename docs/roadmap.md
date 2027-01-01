# Roadmap

[← Back to the README](../README.md)

Planned work, none of it implemented yet. The problems behind most of these items are described in [Failure modes and limitations](failure-modes.md).

- Follow in-document cross-references during retrieval.
- Index multiple rulesets (ADCC, UAEJJF) with explicit ruleset filtering, and extend the golden set with cross-ruleset questions.
- Versioned ingestion with change detection between rulebook releases.
- Automatic citation validation: reject or flag answers whose citations do not match retrieved chunks.
- Run evaluation in CI to catch regressions from prompt, model or chunking changes.
- Hybrid retrieval: combine dense results with keyword search (BM25 or Postgres full-text) for exact technique names and article numbers.
- Structured table extraction for the remaining tables (for example, the division table), so they can be read row by row as the illegal-moves table now is.
