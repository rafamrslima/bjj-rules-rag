# Evaluation results

Current configuration: dense retrieval (top 20) + cross-encoder reranking to top 10,
scored with RAGAS on the 20-question golden set in `eval_questions.json`.
Both runs cover all 20 questions. Raw per-question scores are in `results/`.

| Judge | Faithfulness | Answer relevancy | Context precision | Context recall |
|---|---|---|---|---|
| Ollama `llama3` | 0.784 | 0.815 | 0.716 | 0.927 |
| OpenAI `gpt-4o` | 0.798 | 0.797 | 0.653 | 0.650 |

Source files:

- `results/ollama_llama3_rerank-top10_scores.csv`
- `results/openai_gpt-4o_rerank-top10_scores.csv`

How to read this:

- The two judges agree closely on faithfulness and answer relevancy, which suggests
  those scores reflect the system rather than one judge's quirks.
- They disagree on context recall (0.927 vs 0.650). Treat recall as judge-sensitive
  and read it as a relative signal between configurations, not an absolute measure.
- Each run regenerates the answers, so the two rows are not scored on identical text.
- LLM-judged metrics are noisy; each configuration was scored once, at temperature 0.
  Judgments were not manually audited.

For the configuration comparison (no reranking vs rerank top-5 vs rerank top-10),
see the Evaluation section of the README.
