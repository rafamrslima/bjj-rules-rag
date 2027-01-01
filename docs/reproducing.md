# Reproducing the corpus

[← Back to the README](../README.md)

The commands are in the [Quickstart](../README.md#quickstart). This page covers what they do, what they refuse to do, and how to rebuild the corpus behind the older v6.1 evaluation runs.

## What is and is not in the repository

The rulebook PDF and the text extracted from it are **not in this repository**: the rulebook is the property of the IBJJF. What the repository ships is the extraction process. You download the official PDF yourself, and `bjj-prepare` turns it into `IBJJF_RULES.txt` on your machine. Both files are gitignored.

[`data/illegal_moves.json`](../data/illegal_moves.json) is committed. It is factual data, the legality matrix of the illegal-moves table (which move is illegal for which division), transcribed by hand from the IBJJF Rules Book, November 2026 (version 7.0), "TABLE: Technical Fouls – Illegal Moves" (p. 29, rule 6.2.3 N). The source is cited in the file itself.

Embeddings run on your machine through Ollama. Generation calls the OpenAI API (`gpt-4o-mini`), so an `OPENAI_API_KEY` is required; there is no setting to switch generation to a local model yet.

## `bjj-prepare`

- **Editions.** It accepts November 2026 (version 7.0, which the current evaluation was run against) and June 2024 (version 6.1, used by the older runs), and refuses any other. The first line of `IBJJF_RULES.txt` says which edition it came from.
- **Failure.** It writes nothing if the PDF is missing, unreadable or an unsupported edition, and it writes the output in one atomic rename, so it never leaves a partial file.
- **Overwriting.** It will not replace an existing `IBJJF_RULES.txt` with different content unless you pass `--force` (or `-o other.txt` to write elsewhere).

## `bjj-ingest`

It is safe to re-run: it reads `IBJJF_RULES.txt` and `data/illegal_moves.json` and replaces the whole corpus in one transaction. The November 2026 corpus is 272 text chunks + 26 illegal-moves chunks = 298.

## Rebuilding the June 2024 corpus (older evaluation runs)

The committed illegal-moves data is for version 7.0, so do not ingest it with the June 2024 text. To rebuild the corpus of the v6.1 evaluation runs, also take `data/illegal_moves.json` and the code from commit `8a23df7`.

That corpus was extracted from the June 2024 PDF before `bjj-prepare` existed. On the same PDF, `bjj-prepare` reproduces it with the same 268 text chunks and identical section labels. 262 chunks are byte-identical. The other 6 differ only in figure and table text: line breaks between the rows of the points table, the order of the scoreboard labels, two "m² AREA" figure labels, one row of figure numbers, and a stray space before a full stop. The text of every rule is the same.
