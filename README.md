[![CI](https://github.com/rafamrslima/bjj-rules-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/rafamrslima/bjj-rules-rag/actions/workflows/ci.yml)

# bjj-rules-rag

Scoped, cited, measured question answering (RAG) over the IBJJF Rules Book v7.0 (November 2026): every answer comes from one named ruleset and cites the numbered rule behind it.

![Terminal demo: bjj-ask is asked whether a straight foot lock is illegal for an adult white belt. It answers yes, it is illegal, citing rule 6.2.3 N, row 8 of the illegal-moves table, and prints the full section path under Sources.](docs/demo.gif)

| Headline numbers | |
|---|---|
| Corpus | 298 chunks (272 rule text + 26 illegal-moves table) |
| Golden set | 32 hand-written questions |
| Faithfulness | 0.834 |
| Answer relevancy | 0.820 |
| Context precision | 0.634 |
| Context recall | 0.792 |

RAGAS means from the latest run (2027-01-01) on the v7.0 corpus, judged by OpenAI `gpt-4o`. Details: [Results](#results) and [`eval/results.md`](eval/results.md).

## Quickstart

You need Docker, [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com) (running, for local embeddings) and an OpenAI API key (for generation).

**1. Clone and configure.**

```bash
git clone https://github.com/rafamrslima/bjj-rules-rag.git
cd bjj-rules-rag
cp .env.example .env
```

Edit `.env`: set `POSTGRES_PASSWORD`, the same password in `DATABASE_URL`, and `OPENAI_API_KEY`.

**2. Start the vector store and get the embedding model.**

```bash
docker compose up -d    # Postgres 17 + pgvector on localhost:5433
ollama pull nomic-embed-text
```

**3. Download the rulebook.** Get the English Rules Book PDF from the IBJJF's [Books and Videos](https://ibjjf.com/books-videos) page and save it in the repository root as `2026NOV_IBJJF_Rules_EN.pdf`. The page still labels it v6.0; the PDF itself is v7.0, November 2026. It is not in this repository because it is the IBJJF's property.

**4. Extract, ingest, ask.**

```bash
uv sync
uv run bjj-prepare 2026NOV_IBJJF_Rules_EN.pdf   # writes IBJJF_RULES.txt
uv run bjj-ingest                               # embeds and stores 298 chunks
uv run bjj-ask "Is a straight foot lock illegal for an adult white belt?"
```

Supported editions, overwrite and re-run behaviour, and how to rebuild the evaluated corpus: [docs/reproducing.md](docs/reproducing.md).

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

**Ingestion.** `bjj-prepare` ([`src/bjj_rules_rag/prepare.py`](src/bjj_rules_rag/prepare.py)) extracts the official PDF with [pdfminer.six](https://github.com/pdfminer/pdfminer.six) and normalizes it into `IBJJF_RULES.txt`. It:

- checks the edition markers printed in the PDF, refuses unsupported editions, and records the edition on the first line of the output;
- drops the running footer and page numbers, and rejoins wrapped lines (undoing line-end hyphenation);
- places every rule number directly before its text, because the citations depend on them.

The output is deterministic: the same PDF always gives a byte-identical file. Tables are kept as serialized text, one row per line, not as structured data. The exception is the illegal-moves table (rule 6.2.3 N): its legality marks are red dots, which text extraction loses, so that matrix (26 moves × 6 age/belt divisions) is transcribed by hand into [`data/illegal_moves.json`](data/illegal_moves.json) and ingested as structured data.

**Chunking.** Chunks follow the document's own structure. Rulebooks are written as numbered articles meant to be read on their own, so this keeps a rule and its exceptions together better than fixed-size windows do.

- *Rule text (272 chunks).* The parser tracks the three booklets (Rules Book, General Competition Guidelines, Competition Format Manual), their articles and their numbered rules. Each numbered rule is one chunk, and lettered sub-items (`A)`, `B)`, …) are chunks of their own. Short heading lines such as `6.2.2 Serious Fouls` are folded into the section label of the chunks under them. Rules longer than 1,500 characters are split at line boundaries into evenly sized parts (labelled `part n/m`), with no overlap.
- *Illegal-moves table (26 chunks, one per row).* The data file is validated before anything is written: exactly 26 moves, every move covering all 6 divisions exactly once, 100 illegal marks in total. Each chunk is self-contained, with one verdict per division that names the move and uses a plain division name without negation, such as "Heel hook is legal for Adult brown and black belts in no-gi." The table footnote is included where one applies.
- *Section labels.* Each chunk carries a `source_section` with its fully qualified position, for example `RULES BOOK > ARTICLE 4 – POINT SCORING POSITIONS > 4.4 Mount and Back Mount (4 points) > 4.4.1`. Citations are built from it.

**Embeddings.** `nomic-embed-text` via Ollama (768 dimensions), chosen because it runs locally at no cost. Documents are embedded with the `search_document:` prefix (followed by the section label and the chunk text) and questions with `search_query:`, as the model expects.

**Vector store.** pgvector 0.8.6 on PostgreSQL 17 keeps vectors and metadata in one Postgres instance, which is enough at the scale of one rulebook. An HNSW index serves cosine-distance search.

**Retrieval.** Dense-only: the 20 nearest chunks by cosine distance become candidates for the reranker. Dense retrieval alone can miss exact terms that matter here: technique names ("heel hook", "reaping", "slicer"), division names and article numbers. Hybrid retrieval with keyword search is not implemented yet (see the [roadmap](docs/roadmap.md)).

**Reranking.** The `cross-encoder/ms-marco-MiniLM-L-6-v2` cross-encoder (via sentence-transformers) reranks the candidates and the top 10 go to the generator. It reads the query and passage together, which fixes the most common failure of the first stage: passages that share vocabulary with the question but concern a different division or situation.

**Generation.** `gpt-4o-mini` (OpenAI API, temperature 0) is told to answer only from the supplied passages, to cite each claim by its rule number (for example `(4.1.1)`), to end with a `Sources:` line, and to say so when the passages do not support an answer. `bjj-ask` replaces that line with the full `source_section` of each cited chunk, in order of first citation, and names any cited source that matches no retrieved chunk. Whether a cited rule actually supports the claim is not yet validated automatically.

## Evaluation

Evaluation is the core of this project. Without it, "grounded" is a claim; with it, it is a measurement that can go up or down when the pipeline changes.

### Test set

The golden set has 32 question–answer pairs written by hand against the rulebook, each with a reference answer. It is designed to cover the kinds of questions where retrieval and memory both fail:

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

Configuration: dense retrieval (top 20) + cross-encoder reranking to top 10, over the 298-chunk November 2026 (v7.0) corpus. Judge: OpenAI `gpt-4o`.

| Run | Corpus | n | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|---|---|
| Latest (2027-01-01) | v7.0, 298 chunks | 32 | 0.834 | 0.820 | 0.634 | 0.792 |
| History (2026-12-27) | v6.1, 294 chunks | 30 | 0.876 | 0.809 | 0.655 | 0.772 |
| History (2026-12-26, before the Q30 fix) | v6.1, 294 chunks | 30 | 0.844 | 0.823 | 0.620 | 0.806 |

- **The v7.0 and v6.1 runs are not directly comparable.** The corpus edition, the golden set size and several reference answers all changed. Faithfulness and context precision are lower than in the last v6.1 run; answer relevancy and context recall are higher.
- **The two headline v7.0 changes.** Q31 (straight foot lock, adult white belt) is answered correctly: illegal. Q32 (white belt jumping to closed guard) is incomplete: it says severe foul but does not name summary disqualification (faithfulness 0.000, context recall 0.500).
- **Known wrong answers.** Q12 (spine locks and suplexes) still mixes up two similarly named rows of the table. Q18 (weigh-in) misses the rule that weight is taken once and wrongly infers that athletes weigh in without the gi.
- **Legality questions.** The seven answered from the illegal-moves matrix average 0.952 faithfulness, 0.960 answer relevancy, 0.846 context precision and 0.952 context recall.
- **Out-of-scope questions.** Both were correctly declined, but RAGAS scores a refusal 0 on answer relevancy and context precision. Excluding them (n=30), those averages are 0.875 and 0.676.
- **The golden set caught a real defect (v6.1 runs).** Asked whether knee reaping and heel hooks are treated the same in adult brown belt gi (Q30), the 26 December run said heel hooks are legal there. The rulebook's column label "brown & black belts except Adult No Gi" had put brown and black belts on both sides of the chunk. The chunks now state one verdict per division in plain words, and Q30 answers that both moves are illegal in gi, although its opening sentence still contradicts that conclusion.
- **Earlier 20-question runs are not comparable.** Since then the golden set grew from 20 to 32 questions (adding belt/age legality and out-of-scope questions), the corpus gained the illegal-moves matrix and moved to v7.0 (268 to 298 chunks), and the judge was standardized on `gpt-4o`, where some runs had used a local `llama3`. Comparisons are indicative only. The choice of rerank top 10 came from a configuration comparison in that period, judged by `llama3`; it has not been re-run with the `gpt-4o` judge.

The arithmetic behind the means, per-group scores, per-question weak spots, the Q30 write-up and historical tables are in [`eval/results.md`](eval/results.md).

To reproduce:

```bash
cd eval
uv run evaluate_openAI.py   # gpt-4o judge (uses OpenAI credits)
```

Each run writes per-question scores to `eval/results/` as a CSV. The no-rerank configuration is `user_query(question, rerank=False)`. `eval/evaluate_ollama.py` (local `llama3` judge) is kept only to reproduce the historical baseline.

Raw CSVs are gitignored because their `retrieved_contexts` column holds verbatim rulebook text. Copies without that column (question, generated response, reference answer and the four scores) are committed:

- [Latest 32-question run](eval/results/openai_gpt-4o_32q_rerank-top10_20270101_scores.csv) (2027-01-01, v7.0)
- Historical 30-question runs, v6.1: [2026-12-27](eval/results/openai_gpt-4o_30q_rerank-top10_20261227_scores.csv), [2026-12-26](eval/results/openai_gpt-4o_30q_rerank-top10_scores.csv)
- Historical 20-question reranked runs: [`gpt-4o` judge](eval/results/openai_gpt-4o_rerank-top10_scores.csv), [`llama3` judge](eval/results/ollama_llama3_rerank-top10_scores.csv)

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

## Limitations and roadmap

- [Failure modes and limitations](docs/failure-modes.md): where answers go wrong (flattened tables, retrieval misses, unfollowed cross-references, faithful-but-wrong answers) and what is out of scope, including security and official refereeing use.
- [Roadmap](docs/roadmap.md): hybrid retrieval, cross-reference following, multiple and versioned rulesets, citation validation, evaluation in CI and structured table extraction.

## License

MIT — see [LICENSE](LICENSE).

The IBJJF rulebook is not included in this repository and remains the property of the International Brazilian Jiu-Jitsu Federation. This project is not affiliated with or endorsed by the IBJJF.
