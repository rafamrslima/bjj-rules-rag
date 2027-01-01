# Evaluation results

> Every result on this page was measured on the June 2024 rulebook (version 6.1). Rule numbers,
> table rows and division names (rule 6.2.3 M, Master 7) are those of that edition. The corpus has
> since moved to November 2026 (version 7.0), where the illegal-moves table is rule 6.2.3 N; it has
> not been evaluated yet.

## Current: 30-question golden set, OpenAI `gpt-4o` judge

Run date: 2026-12-27, after the Q30 fix (see below). Scored with RAGAS 0.3.1 on all 30
questions in `eval_questions.json`; every question has all four scores (no missing values).

- **Retrieval:** dense retrieval (top 20) + cross-encoder reranking to top 10
- **Corpus:** 294 chunks: 268 rule-text chunks + 26 illegal-moves matrix chunks (one per row of rule 6.2.3 M)
- **Generator:** `gpt-4o-mini`
- **Retrieval embeddings:** `nomic-embed-text` via Ollama
- **Judge:** OpenAI `gpt-4o`, temperature 0; judge embeddings `text-embedding-3-small`

| Judge | n | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|---|
| OpenAI `gpt-4o` | 30 | 0.876 | 0.809 | 0.655 | 0.772 |

Source file: `results/openai_gpt-4o_30q_rerank-top10_20261227_scores.csv`, a copy of the raw
run output `results/openai_gpt-4o_20261227_120138.csv` with the `retrieved_contexts` column
removed. The raw file is gitignored because that column holds verbatim rulebook text.

### Before / after the Q30 fix

Same golden set, corpus size, retrieval, generator, prompt and judge. The only change
between the runs is how the 26 illegal-moves chunks are rendered as text.

| Metric | Before (2026-12-26) | After (2026-12-27) | Change |
|---|---|---|---|
| Faithfulness | 0.844 | 0.876 | +0.032 |
| Answer relevancy | 0.823 | 0.809 | −0.014 (worse) |
| Context precision | 0.620 | 0.655 | +0.035 |
| Context recall | 0.806 | 0.772 | −0.034 (worse) |

Answer relevancy and context recall went down. Each column is a single LLM-judged run, and
single runs vary from run to run: several questions whose answers do not use the
illegal-moves table also changed score between the two runs (for example Q4, Q7, Q16, Q19).
Q12 got worse for a real reason, though (see "How to read this").

### Defect: Q30 answered that heel hooks are legal in gi

- **Symptom.** In the 26 Dec run, Q30 ("In adult brown belt gi competition, are knee reaping
  and heel hooks treated the same way?") answered that heel hooks are legal for adult brown
  belts in gi. They are illegal there (rule 6.2.3 M, row 17). Faithfulness 0.333, context
  recall 1.000: the right rows were retrieved, so this was not a retrieval problem.
- **Root cause.** Generation misread the chunk. The rulebook column label "Adult to Master 7
  (brown & black belts) except Adult No Gi" defines the gi division by negation. Rendered
  as-is, "brown & black belts" appeared in both the illegal list and the legal list of the
  heel-hook chunk, and the model took the illegal entry as permission.
- **Fix.** Chunk rendering only; the matrix data (`data/illegal_moves.json`) is unchanged.
  Each division now has a plain name with no negation ("Adult to Master 7 brown and black
  belts in gi, and Master brown and black belts in no-gi"), and each chunk states one verdict
  per division, naming the move, for example "Heel hook is illegal for Adult to Master 7
  brown and black belts in gi, …". An intermediate version that added an extra "In gi, … is
  illegal" sentence made the calf slicer read as illegal in gi when other rows were
  retrieved next to it. Manual checks caught it before any evaluation run, and that version
  was dropped.
- **Result.** Q30 now answers that both moves are illegal for adult brown belts in gi,
  citing rows 17 and 19. Faithfulness 0.333 → 0.750, context precision 0.333 → 0.589.
- **Known residual.** The answer still opens with "No, knee reaping and heel hooks are not
  treated the same way", which contradicts its own conclusion that both are prohibited.

### By question group

Current run, averaged over subsets of rows of the same CSV.

| Group | n | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|---|
| Original questions (Q1–Q20) | 20 | 0.871 | 0.837 | 0.655 | 0.700 |
| New questions (Q21–Q30) | 10 | 0.885 | 0.752 | 0.654 | 0.917 |
| Legality, illegal-moves matrix (Q21–Q26) | 6 | 0.850 | 0.951 | 0.826 | 0.944 |
| Out-of-scope (Q27–Q28) | 2 | 1.000 | 0.000 | 0.000 | 1.000 |

### Weak scores among the 10 new questions

Current run, questions with any metric below 0.7:

| Q | Question (short) | Faithfulness | Answer relevancy | Context precision | Context recall | What happened |
|---|---|---|---|---|---|---|
| Q22 | Wrist lock, adult blue belt | 1.000 | 1.000 | 0.667 | 1.000 | Correct "legal", citing row 10. |
| Q23 | Omoplata, 14-year-old | 0.600 | 1.000 | 1.000 | 1.000 | Correct "no", but says the move is legal "only" for 16 and older and adult white belts, leaving out the other adult belts. |
| Q24 | White-belt single leg, head outside | 0.500 | 0.840 | 0.583 | 0.667 | Illegal for white belts but not penalized is correct; omits that the referee restarts the match standing. |
| Q27 | Middleweight limit in kg | 1.000 | 0.000 | 0.000 | 1.000 | Correctly answered "I do not know based on the context provided." |
| Q28 | Black-belt prize money | 1.000 | 0.000 | 0.000 | 1.000 | Correctly answered "I do not know based on the context provided." |
| Q29 | Third stalling penalty while ahead | 1.000 | 0.850 | 1.000 | 0.500 | Third and fourth penalty correct; the full escalation and the "being ahead does not matter" point are missing. |
| Q30 | Knee reaping vs heel hooks, brown belt gi | 0.750 | 0.960 | 0.589 | 1.000 | Both illegal in gi, rows 17 and 19 (fixed); the opening phrase still contradicts the conclusion. |

The remaining new questions (Q21, Q25, Q26) scored 0.7 or higher on every metric. Q21 was
weak in the 26 Dec run (faithfulness 0.600) and is 1.000 now.

How to read this:

- **Q12 is a new wrong answer.** "Are spine locks or suplex takedowns legal?" was answered
  correctly on 26 Dec (context recall 1.000). On 27 Dec it mixes row 2 (choke with spinal
  lock, legal from the 16–17 division up) with row 22 (spinal lock without choke, illegal in
  every division) and says spinal locks are legal for adult brown and black belts in no-gi.
  Context recall 1.000 → 0.000, faithfulness 1.000 → 0.889, context precision 0.767 → 0.600.
  Both rows were retrieved, so this is a generation mix-up between two similarly named
  moves, not a retrieval miss. It is not fixed.
- **Out-of-scope refusals score 0 on answer relevancy and context precision.** RAGAS scores
  a non-committal answer as irrelevant, and no retrieved chunk is relevant when the rulebook
  does not contain the answer. Both refusals are the correct behavior, and they pull the
  30-question averages down: excluding Q27–Q28, answer relevancy is 0.867 and context
  precision 0.702 (n=28).
- LLM-judged metrics are noisy; each run was scored once, at temperature 0. Judgments were
  not manually audited.

## Previous 30-question run (2026-12-26, before the Q30 fix)

Same configuration as the current run, with the original rendering of the illegal-moves
chunks (rulebook column labels as bare lists). This is the "before" in the table above.

| Judge | n | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|---|
| OpenAI `gpt-4o` | 30 | 0.844 | 0.823 | 0.620 | 0.806 |

| Group | n | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|---|
| Original questions (Q1–Q20) | 20 | 0.843 | 0.858 | 0.599 | 0.750 |
| New questions (Q21–Q30) | 10 | 0.848 | 0.753 | 0.662 | 0.917 |
| Legality, illegal-moves matrix (Q21–Q26) | 6 | 0.858 | 0.953 | 0.881 | 0.944 |
| Out-of-scope (Q27–Q28) | 2 | 1.000 | 0.000 | 0.000 | 1.000 |

Source file: `results/openai_gpt-4o_30q_rerank-top10_scores.csv` (copy of
`results/openai_gpt-4o_20261226_200238.csv` without `retrieved_contexts`).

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

**Comparing with the 30-question results is indicative, not apples-to-apples.** The
30-question runs differ in question set (30 vs 20), corpus (294 vs 268 chunks) and
regenerated answers. The `llama3` row additionally uses a different judge: a local 8B model,
which was much more lenient on context recall (0.927 vs 0.650 from `gpt-4o` in the same
period), so it should not be compared with the current numbers at all. The closest
comparison is the historical `gpt-4o` row against the first 30-question run (26 Dec)
restricted to the same 20 questions:

| Metric | Historical `gpt-4o`, 20q, 268 chunks | 26 Dec `gpt-4o`, Q1–Q20, 294 chunks | Change |
|---|---|---|---|
| Faithfulness | 0.798 | 0.843 | +0.045 |
| Answer relevancy | 0.797 | 0.858 | +0.061 |
| Context precision | 0.653 | 0.599 | −0.054 (worse) |
| Context recall | 0.650 | 0.750 | +0.100 |

Context precision got worse on the original 20 questions. Single runs of a noisy judge,
so small differences may not be meaningful. The current run's Q1–Q20 figures are in the
by-group table above.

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
