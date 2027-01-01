[![CI](https://github.com/rafamrslima/bjj-rules-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/rafamrslima/bjj-rules-rag/actions/workflows/ci.yml)

# bjj-rules-rag

A retrieval-augmented question-answering system for Brazilian Jiu-Jitsu competition rules. Every answer is grounded in, and cited from, a specific published ruleset (IBJJF Rules Book, November 2026, version 7.0).

```
Q: How close to the crease of the wrist must an athlete's Gi sleeve reach when their arms are extended forward?
A: An athlete's Gi sleeve must come to no more than 2 cm from the athlete's wrist when the arm is extended
   straight parallel to the ground (8.1.7).

   Sources:
   [1] RULES BOOK > ARTICLE 8 – OBLIGATIONS, BANS, AND DEMANDS > 8.1 Gis and Uniforms > 8.1.7
```

## Why RAG

BJJ rules are public, and a capable base LLM will answer many rules questions from memory. That is the problem this project is built around, not a reason to skip retrieval.

Answers from memory fail in ways that matter here. They are often wrong on specifics: point values, time limits, which submissions are legal at which belt and age division. They come without sources, so a referee, coach or athlete cannot check them. And they mix rulesets: IBJJF, ADCC, UAEJJF and various submission-only formats differ on exactly the questions people ask (heel hooks, slams, stalling penalties, advantages), and a model recalling "BJJ rules" in general will blend them without saying so.

So the value of RAG here is not access to hidden information. It is that the answer is:

- **Scoped** to one named ruleset and version, not to whatever the model remembers.
- **Cited** to the numbered rule it came from, so it can be checked in seconds.
- **Measured**, with faithfulness to the retrieved text scored on a fixed evaluation set, so the claim that answers are grounded rests on numbers, not anecdotes.

The goal is an answer you can verify rather than one you have to trust. A system that answers from the rulebook and says when the rulebook does not cover a question is more useful than a more fluent system that is sometimes confidently wrong.

## Architecture

```
PDF ruleset ──► ingestion ──► chunking ──► embeddings ──► vector store
                                                              │
question ──► query embedding ──► dense retrieval (top 20) ──► reranker ──► top-10 chunks
                                                                                │
                                                         LLM generation with citations ◄┘
```

**Ingestion.** The source is the official IBJJF Rules Book PDF (`2026NOV_IBJJF_Rules_EN.pdf`, November 2026, version 7.0). `bjj-prepare` extracts it with [pdfminer.six](https://github.com/pdfminer/pdfminer.six) and normalizes it into `IBJJF_RULES.txt` ([`src/bjj_rules_rag/prepare.py`](src/bjj_rules_rag/prepare.py)): it first checks the edition markers printed in the PDF, refuses any edition other than November 2026 (version 7.0) or June 2024 (version 6.1), and records the edition on the first line of the output; then it drops the running page footer and page numbers, rejoins wrapped lines (undoing line-end hyphenation), and places every rule number directly before its text, because the citations depend on them. The output is deterministic: the same PDF always gives a byte-identical file. Tables (for example, the division table and the illegal-moves table) are not extracted as structured data: they are kept as serialized text, one row per line. The per-division legality marks in the illegal-moves table are graphical (red dots), so they are lost in extraction; that matrix (26 moves × 6 age/belt divisions) is instead transcribed by hand into [`data/illegal_moves.json`](data/illegal_moves.json) and ingested as structured data (see Chunking).

**Chunking.** Chunks follow the document's own structure: the parser tracks the ruleset's three booklets (Rules Book, General Competition Guidelines, Competition Format Manual), their articles and their numbered rules, and makes one chunk per numbered rule, with lettered sub-items (`A)`, `B)`, …) as chunks of their own. Short heading lines such as `6.2.2 Serious Fouls` are folded into the section label of the chunks under them instead of becoming chunks. Rules longer than 1,500 characters are split at line boundaries into evenly sized parts (labelled `part n/m`), with no overlap. The result is 272 text chunks. `bjj-ingest` then adds one chunk per row of the illegal-moves table, generated from `data/illegal_moves.json` (26 chunks, 298 in total). The data file is validated before anything is written (exactly 26 moves, every move covering all 6 divisions exactly once, 100 illegal marks in total), and each chunk is self-contained, with one verdict per division that names the move and uses a plain division name without negation, such as "Illegal moves table (IBJJF Rules Book, November 2026, rule 6.2.3 N), row 17: Heel hook. … Heel hook is illegal for Adult to Master 8 brown and black belts in gi, and Master brown and black belts in no-gi. Heel hook is legal for Adult brown and black belts in no-gi.", including the table footnote where one applies. Rulebooks are written as numbered articles that are meant to be read on their own, so structure-aware chunking keeps a rule and its exceptions together better than fixed-size windows do. Each chunk carries a `source_section` label with its fully qualified position, for example `RULES BOOK > ARTICLE 4 – POINT SCORING POSITIONS > 4.4 Mount and Back Mount (4 points) > 4.4.1`, which is what the citations are built from.

**Embeddings.** `nomic-embed-text` via Ollama (768 dimensions), chosen because it runs locally at no cost. Documents are embedded with the `search_document:` prefix (followed by the section label and the chunk text) and questions with `search_query:`, as the model expects.

**Vector store.** pgvector 0.8.6 on PostgreSQL 17. pgvector keeps vectors and metadata in one Postgres instance, which is enough at the scale of one rulebook; an HNSW index serves cosine-distance search.

**Retrieval.** Retrieval is dense-only: the question is embedded and the 20 nearest chunks by cosine distance are retrieved as candidates for the reranker. Dense retrieval alone can miss exact terms that matter in this domain: technique names ("heel hook", "reaping", "slicer"), division names and article numbers. Hybrid retrieval with keyword search is not implemented yet (see the roadmap).

**Reranking.** Candidates are reranked with the `cross-encoder/ms-marco-MiniLM-L-6-v2` cross-encoder (via sentence-transformers) and the top 10 go to the generator. The cross-encoder reads the query and passage together, which fixes the most common failure of the first stage: passages that share vocabulary with the question but concern a different division or situation.

**Generation.** `gpt-4o-mini` (OpenAI API, temperature 0) is told to answer only from the supplied passages, to cite each claim by its rule number (for example `(4.1.1)`) and to end with a `Sources:` line, and to say the ruleset does not address the question when the passages do not support an answer. `bjj-ask` replaces that line with the full `source_section` of each cited chunk, in order of first citation, and names any cited source that matches no retrieved chunk. Whether a cited rule actually supports the claim is not yet validated automatically.

## Evaluation

Evaluation is the core of this project. Without it, "grounded" is a claim; with it, it is a measurement that can go up or down when the pipeline changes.

### Test set

The golden set has 30 question–answer pairs written by hand against the rulebook, each with a reference answer. It is designed to cover the kinds of questions where retrieval and memory both fail:

- **Direct lookups**: point values, match durations, and similar single-article facts.
- **Division-conditional rules**: legality of techniques by belt, age and gi/no-gi, where the answer depends on a table or a cross-reference.
- **Multi-hop questions**: answers that need two or more articles, such as a penalty plus its escalation rule.
- **Ruleset confusion traps**: questions whose answer differs between IBJJF and other rulesets, to catch answers drawn from memory.
- **Out-of-scope questions**: questions the rulebook does not answer, where the correct response is to say so.

The set lives in [`eval/eval_questions.json`](eval/eval_questions.json).

### Metrics

Scored with RAGAS 0.3.1:

| Metric | What it measures |
|---|---|
| Faithfulness | Share of claims in the answer that are supported by the retrieved context. The main guard against hallucination. |
| Answer relevancy | Whether the answer addresses the question that was asked. |
| Context precision | Whether the relevant chunks are ranked near the top of what was retrieved. |
| Context recall | Whether the retrieved context contains everything needed for the reference answer. |

The judge model is `gpt-4o` via the OpenAI API (judge embeddings `text-embedding-3-small`), at temperature 0 with RAGAS's default seed. LLM-judged metrics are noisy and each run is scored once, so scores vary from run to run. Judgments were not manually audited, so the scores should be read as a relative signal between runs, not as an absolute measure of quality.

### Results

These results were measured on the previous edition of the rulebook (June 2024, version 6.1) and its illegal-moves matrix. The evaluation has not been re-run on the November 2026 corpus, and the golden set's reference answers still describe the June 2024 rules.

Latest evaluated configuration: dense retrieval (top 20) + cross-encoder reranking to top 10, over the 294-chunk June 2024 corpus, scored on all 30 questions on 2026-12-27.

| Run | n | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|---|
| Current (2026-12-27) | 30 | 0.876 | 0.809 | 0.655 | 0.772 |
| Baseline (2026-12-26, before the Q30 fix) | 30 | 0.844 | 0.823 | 0.620 | 0.806 |

The golden set caught a real defect in the baseline run: asked whether knee reaping and heel hooks are treated the same in adult brown belt gi, the model said heel hooks are legal there (faithfulness 0.333), because the rulebook's column label "brown & black belts except Adult No Gi" put brown and black belts on both sides of the chunk. The illegal-moves chunks now state one verdict per division in plain words, and Q30 answers that both moves are illegal in gi (faithfulness 0.750). Its opening sentence still contradicts that conclusion. Between the two runs, answer relevancy fell by 0.014 and context recall by 0.034. These are single LLM-judged runs with run-to-run variance, but one drop is a real regression: Q12 (spine locks and suplexes) is now answered wrongly, mixing up two similarly named rows of the table (context recall 1.000 → 0.000).

On the six legality questions answered from the illegal-moves matrix, the current averages are 0.850 faithfulness, 0.951 answer relevancy, 0.826 context precision and 0.944 context recall. The two out-of-scope questions were correctly declined, but RAGAS scores a refusal 0 on answer relevancy and context precision, which pulls those two averages down.

What changed before the 30-question runs: the golden set grew from 20 to 30 questions (adding belt/age legality and out-of-scope questions), the corpus grew from 268 to 294 chunks with the illegal-moves matrix, and the judge was standardized on OpenAI `gpt-4o`; Ollama is now used only for retrieval embeddings. The earlier 20-question numbers are kept in [`eval/results.md`](eval/results.md) as a historical baseline. Because the question set, corpus and (for the local `llama3` runs) judge all differ, comparing them with the current numbers is indicative only, not apples-to-apples. The choice of rerank top 10 came from a configuration comparison in that historical baseline, judged by the local `llama3` model; it has not been re-run with the `gpt-4o` judge.

The before/after comparison, the Q30 defect write-up, per-group scores, the per-question weak spots and the historical tables are in [`eval/results.md`](eval/results.md).

To reproduce:

```bash
cd eval
uv run evaluate_openAI.py   # gpt-4o judge (uses OpenAI credits)
```

Each run writes per-question scores to `eval/results/` as a CSV. The no-rerank configuration is `user_query(question, rerank=False)`. `eval/evaluate_ollama.py` (local `llama3` judge) is kept only to reproduce the historical baseline.

Raw result CSVs are gitignored because their `retrieved_contexts` column holds verbatim rulebook text. The repository includes copies with that column removed of the current 30-question run, `eval/results/openai_gpt-4o_30q_rerank-top10_20261227_scores.csv`, of the 2026-12-26 baseline run, `eval/results/openai_gpt-4o_30q_rerank-top10_scores.csv`, and of the historical 20-question reranked runs, `eval/results/openai_gpt-4o_rerank-top10_scores.csv` and `eval/results/ollama_llama3_rerank-top10_scores.csv`. They keep the question, generated response, reference answer and the four metric scores.

## Tech stack

- **Language:** Python 3.13, managed with [uv](https://docs.astral.sh/uv/)
- **PDF parsing:** [pdfminer.six](https://github.com/pdfminer/pdfminer.six) (pure Python), plus text normalization (`bjj-prepare`)
- **Embeddings:** `nomic-embed-text` (768 dimensions)
- **Vector store:** pgvector 0.8.6 on PostgreSQL 17
- **Keyword search:** none yet (dense retrieval only)
- **Reranker:** `cross-encoder/ms-marco-MiniLM-L-6-v2`
- **LLM:** `gpt-4o-mini` via the OpenAI API for generation; local inference via [Ollama](https://ollama.com) for embeddings
- **Orchestration:** plain Python, no framework
- **Evaluation:** RAGAS 0.3.1, with `gpt-4o` via the OpenAI API as the judge
- **Interface:** CLI (`bjj-prepare`, `bjj-ingest`, `bjj-ask`)
- **Infrastructure:** Docker Compose (a single pgvector container)

## Setup

### Prerequisites

- Docker
- [uv](https://docs.astral.sh/uv/) (for running outside Docker)
- [Ollama](https://ollama.com), for local embeddings
- An OpenAI API key, for generation

### Reproduce it yourself

The rulebook PDF and the text extracted from it are **not in this repository**: the rulebook is the property of the IBJJF. What the repository ships is the extraction process. You download the official PDF yourself, and `bjj-prepare` turns it into `IBJJF_RULES.txt` on your machine. Both files are gitignored.

[`data/illegal_moves.json`](data/illegal_moves.json) is committed. It is factual data, the legality matrix of the illegal-moves table (which move is illegal for which division), transcribed by hand from the IBJJF Rules Book, November 2026 (version 7.0), "TABLE: Technical Fouls – Illegal Moves" (p. 29, rule 6.2.3 N). The source is cited in the file itself.

Embeddings run on your machine through Ollama; generation calls the OpenAI API, so an `OPENAI_API_KEY` is required.

1. **Download the rulebook.** Get the English Rules Book, November 2026 (version 7.0), from the IBJJF at <https://ibjjf.com/books-videos> and save it, for example as `2026NOV_IBJJF_Rules_EN.pdf` in the repository root. `bjj-prepare` also accepts the June 2024 edition (version 6.1), which the published evaluation was built against, and refuses any other. The committed illegal-moves data is for version 7.0, so do not ingest it with the June 2024 text: to rebuild the evaluated corpus, also take `data/illegal_moves.json` and the code from commit `8a23df7`. The first line of `IBJJF_RULES.txt` says which edition it came from.

2. **Configure and start the vector store.**

   ```bash
   git clone https://github.com/rafamrslima/bjj-rules-rag.git
   cd bjj-rules-rag
   cp .env.example .env    # set POSTGRES_PASSWORD, the same password in DATABASE_URL, and OPENAI_API_KEY
   docker compose up -d    # Postgres 17 + pgvector on localhost:5433; creates the rules table on first start
   ollama pull nomic-embed-text
   ```

3. **Install, extract, ingest, ask.**

   ```bash
   uv sync
   uv run bjj-prepare 2026NOV_IBJJF_Rules_EN.pdf   # writes IBJJF_RULES.txt
   uv run bjj-ingest                                # 272 text chunks + 26 illegal-moves chunks = 298
   uv run bjj-ask "Is a heel hook legal for an adult brown belt in no-gi?"
   ```

`bjj-prepare` writes nothing if the PDF is missing, unreadable or an unsupported edition, and it writes the output in one atomic rename, so it never leaves a partial file. It will not replace an existing `IBJJF_RULES.txt` with different content unless you pass `--force` (or `-o other.txt` to write elsewhere). `bjj-ingest` is safe to re-run: it reads `IBJJF_RULES.txt` and `data/illegal_moves.json` and replaces the whole corpus in one transaction.

The corpus used for the published evaluation was extracted from the June 2024 PDF before `bjj-prepare` existed. On the same PDF, `bjj-prepare` reproduces it with the same 268 text chunks and identical section labels. 262 chunks are byte-identical. The other 6 differ only in figure and table text: line breaks between the rows of the points table, the order of the scoreboard labels, two "m² AREA" figure labels, one row of figure numbers, and a stray space before a full stop. The text of every rule is the same.

### Using a hosted model

Generation already uses a hosted model (`gpt-4o-mini`), configured through `OPENAI_API_KEY`; there is no setting to switch it to a local model yet.

## Failure modes and limitations

**Tables are read as flat text.** The division and illegal-moves tables are kept as serialized text rather than extracted as structured rows. Even when the right table is retrieved, the model can struggle to read it: before the illegal-moves matrix was added as structured chunks, asked under which divisions heel hooks and knee reaping are allowed, it answered that they are not allowed in any division. With the matrix chunks that question is now answered correctly. Reading the matrix chunks still fails in two known ways (see Evaluation): a rulebook column label that defined a division by negation made the model invert a verdict (fixed by rendering plain division names), and when several similarly named moves are retrieved together the model can take one row's verdict for another (the spine-lock question, not fixed).

**Gaps in the extracted text.** Some rules are not fully present in the ingested text. The per-division legality marks of the illegal-moves table are graphical and do not survive text extraction, so the text alone cannot answer which belt may use a given technique. The matrix is therefore modeled as structured data ([`data/illegal_moves.json`](data/illegal_moves.json)), transcribed by hand from the PDF, and legality-by-belt questions are answered from the 26 chunks generated from it, one per move. Like the table problem, this is a corpus and parsing problem, not a retrieval-algorithm problem: the fix is better extraction (here, manual transcription), not a better retriever. The transcription is only as correct as the hand check behind it; validation catches structural errors (missing divisions, wrong mark count), not a dot placed in the wrong column.

**Retrieval misses.** If the article that answers a question is not in the top-k after reranking, the model either declines or answers from a partial context. Context recall on the golden set is the direct measure of this.

**Cross-references.** Rules often say "see Article X". The pipeline does not follow these references, so multi-hop answers depend on both articles being retrieved independently.

**Faithful is not the same as correct.** Faithfulness measures whether the answer matches the retrieved text, not whether it is right. A faithful answer built on the wrong passage (for example, the juvenile division's rule when the adult rule was asked about) scores well on faithfulness and is still wrong. Context precision and the division-conditional questions in the golden set exist to catch this, but not perfectly.

**Ruleset versioning.** The index holds one version of one ruleset. IBJJF revises its rules periodically; a production system would need versioned ingestion, a version filter at query time, and answers that state which version they cite.

**Evaluation coverage.** 30 hand-written questions do not cover the long tail of edge cases that come up at real events. The metrics are a regression signal for this set, not a guarantee.

**Security is out of scope.** The system ingests one trusted PDF. It does not defend against prompt injection in source documents or user queries, SSRF or untrusted document ingestion, or abuse of a public endpoint. Accepting user-supplied documents or exposing a public API would require input sanitization, isolation of retrieved content from instructions, rate limiting and authentication.

**Not an official source.** Answers are a reading aid. Refereeing decisions follow the official rulebook and the referees on the day.

## Roadmap

- Follow in-document cross-references during retrieval.
- Index multiple rulesets (ADCC, UAEJJF) with explicit ruleset filtering, and extend the golden set with cross-ruleset questions.
- Versioned ingestion with change detection between rulebook releases.
- Automatic citation validation: reject or flag answers whose citations do not match retrieved chunks.
- Run evaluation in CI to catch regressions from prompt, model or chunking changes.
- Hybrid retrieval: combine dense results with keyword search (BM25 or Postgres full-text) for exact technique names and article numbers.
- Structured table extraction for the remaining tables (for example, the division table), so they can be read row by row as the illegal-moves table now is.

## License

MIT — see [LICENSE](LICENSE).

The IBJJF rulebook is not included in this repository and remains the property of the International Brazilian Jiu-Jitsu Federation. This project is not affiliated with or endorsed by the IBJJF.
