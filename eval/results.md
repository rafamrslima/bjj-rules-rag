# Evaluation results

## Current: 30-question golden set, OpenAI `gpt-4o` judge

Run date: 2026-12-26. Scored with RAGAS 0.3.1 on all 30 questions in `eval_questions.json`;
every question has all four scores (no missing values).

- **Retrieval:** dense retrieval (top 20) + cross-encoder reranking to top 10
- **Corpus:** 294 chunks: 268 rule-text chunks + 26 illegal-moves matrix chunks (one per row of rule 6.2.3 M)
- **Generator:** `gpt-4o-mini`
- **Retrieval embeddings:** `nomic-embed-text` via Ollama
- **Judge:** OpenAI `gpt-4o`, temperature 0; judge embeddings `text-embedding-3-small`

| Judge | n | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|---|
| OpenAI `gpt-4o` | 30 | 0.844 | 0.823 | 0.620 | 0.806 |

Source file: `results/openai_gpt-4o_30q_rerank-top10_scores.csv`, a copy of the raw run
output `results/openai_gpt-4o_20261226_200238.csv` with the `retrieved_contexts` column
removed. The raw file is gitignored because that column holds verbatim rulebook text.

### By question group

Same run, same CSV, averaged over subsets of rows.

| Group | n | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|---|
| Original questions (Q1–Q20) | 20 | 0.843 | 0.858 | 0.599 | 0.750 |
| New questions (Q21–Q30) | 10 | 0.848 | 0.753 | 0.662 | 0.917 |
| Legality, illegal-moves matrix (Q21–Q26) | 6 | 0.858 | 0.953 | 0.881 | 0.944 |
| Out-of-scope (Q27–Q28) | 2 | 1.000 | 0.000 | 0.000 | 1.000 |

### Weak scores among the 10 new questions

Questions with any metric below 0.7:

| Q | Question (short) | Faithfulness | Answer relevancy | Context precision | Context recall | What happened |
|---|---|---|---|---|---|---|
| Q21 | Bicep slicer, purple belt, gi | 0.600 | 0.924 | 1.000 | 1.000 | Correct "no", but the explanation leaves blue and purple belts out of the list of divisions where the move is illegal. |
| Q24 | White-belt single leg, head outside | 0.750 | 0.866 | 0.639 | 0.667 | Says the athlete is not penalized; omits that the referee restarts the match standing. |
| Q27 | Middleweight limit in kg | 1.000 | 0.000 | 0.000 | 1.000 | Correctly answered "I do not know based on the context provided." |
| Q28 | Black-belt prize money | 1.000 | 0.000 | 0.000 | 1.000 | Correctly answered "I do not know based on the context provided." |
| Q29 | Third stalling penalty while ahead | 1.000 | 0.850 | 1.000 | 0.500 | Third and fourth penalty correct; the full escalation and the "being ahead does not matter" point are missing. |
| Q30 | Knee reaping vs heel hooks, brown belt gi | 0.333 | 0.960 | 0.333 | 1.000 | **Wrong answer.** Says heel hooks are legal for adult brown belts in gi; the matrix makes both illegal in gi. |

The remaining new questions (Q22, Q23, Q25, Q26) scored 0.7 or higher on every metric.

How to read this:

- **Out-of-scope refusals score 0 on answer relevancy and context precision.** RAGAS scores
  a non-committal answer as irrelevant, and no retrieved chunk is relevant when the rulebook
  does not contain the answer. Both refusals are the correct behavior, and they pull the
  30-question averages down: excluding Q27–Q28, answer relevancy is 0.882 and context
  precision 0.664 (n=28).
- **Q30 is a real correctness failure.** The right row of the matrix (row 17, heel hook) was
  retrieved (context recall 1.000), and the answer still states the opposite of what it says
  for adult brown belts in gi. Six single-move legality questions scored well (Q21–Q26 above), but this
  two-move comparison did not.
- LLM-judged metrics are noisy; the run was scored once, at temperature 0. Judgments were not
  manually audited.

## Historical baseline: 20-question golden set (superseded)

These runs predate the illegal-moves matrix chunks: the corpus was 268 rule-text chunks and
the golden set had 20 questions (now Q1–Q20). Configuration was the same dense top 20 +
rerank to top 10. Two judges were used: a local Ollama `llama3` (8B) and OpenAI `gpt-4o`.
The project has since standardized on `gpt-4o` as the judge; Ollama is now used only for
retrieval embeddings.

| Judge | n | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|---|
| Ollama `llama3` (historical) | 20 | 0.784 | 0.815 | 0.716 | 0.927 |
| OpenAI `gpt-4o` (historical) | 20 | 0.798 | 0.797 | 0.653 | 0.650 |

Source files:

- `results/ollama_llama3_rerank-top10_scores.csv`
- `results/openai_gpt-4o_rerank-top10_scores.csv`

**Comparing with the current results is indicative, not apples-to-apples.** The current run
differs in question set (30 vs 20), corpus (294 vs 268 chunks) and regenerated answers. The
`llama3` row additionally uses a different judge: a local 8B model, which was much more
lenient on context recall (0.927 vs 0.650 from `gpt-4o` in the same period), so it should not
be compared with the current numbers at all. The closest comparison is the historical
`gpt-4o` row against the current run restricted to the same 20 questions (Q1–Q20 above):

| Metric | Historical `gpt-4o`, 20q, 268 chunks | Current `gpt-4o`, Q1–Q20, 294 chunks | Change |
|---|---|---|---|
| Faithfulness | 0.798 | 0.843 | +0.045 |
| Answer relevancy | 0.797 | 0.858 | +0.061 |
| Context precision | 0.653 | 0.599 | −0.054 (worse) |
| Context recall | 0.650 | 0.750 | +0.100 |

Context precision got worse on the original 20 questions. Single runs of a noisy judge,
so small differences may not be meaningful.

### Historical configuration comparison (Ollama `llama3` judge)

The choice of rerank top 10 was made from this comparison on the 20-question set and the
268-chunk corpus, judged by the local `llama3` model. These numbers are kept for the record
of that decision; they are not current and are not comparable with the `gpt-4o` results.

| Configuration | Faithfulness | Answer relevancy | Context precision | Context recall | Source |
|---|---|---|---|---|---|
| Dense retrieval, top 10, no reranking | 0.859 | 0.895 | 0.720 | 0.817 | `ollama_llama3_20261017_062651.csv` |
| + rerank, 20 candidates → top 5 | 0.663 | 0.773 | 0.753 | 0.885 | `ollama_llama3_20261018_020111.csv` |
| + rerank, 20 candidates → top 10 | 0.784 | 0.815 | 0.716 | 0.927 | `ollama_llama3_rerank-top10.csv` |

Under that judge, reranking down to 5 chunks raised context precision and recall but cut
faithfulness: with fewer passages, the model filled gaps with claims the context did not
support. Keeping 10 reranked chunks recovered most of the faithfulness and gave the best
context recall. The no-rerank configuration has not been re-scored with the `gpt-4o` judge.
