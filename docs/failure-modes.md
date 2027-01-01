# Failure modes and limitations

[← Back to the README](../README.md)

**Tables are read as flat text.** The division and illegal-moves tables are kept as serialized text rather than extracted as structured rows. Even when the right table is retrieved, the model can struggle to read it: before the illegal-moves matrix was added as structured chunks, asked under which divisions heel hooks and knee reaping are allowed, it answered that they are not allowed in any division. With the matrix chunks that question is now answered correctly. Reading the matrix chunks still fails in two known ways (see [Evaluation](../README.md#evaluation)): a rulebook column label that defined a division by negation made the model invert a verdict (fixed by rendering plain division names), and when several similarly named moves are retrieved together the model can take one row's verdict for another (the spine-lock question, not fixed).

**Gaps in the extracted text.** Some rules are not fully present in the ingested text. The per-division legality marks of the illegal-moves table are graphical and do not survive text extraction, so the text alone cannot answer which belt may use a given technique. The matrix is therefore modeled as structured data ([`data/illegal_moves.json`](../data/illegal_moves.json)), transcribed by hand from the PDF, and legality-by-belt questions are answered from the 26 chunks generated from it, one per move. Like the table problem, this is a corpus and parsing problem, not a retrieval-algorithm problem: the fix is better extraction (here, manual transcription), not a better retriever. The transcription is only as correct as the hand check behind it; validation catches structural errors (missing divisions, wrong mark count), not a dot placed in the wrong column.

**Retrieval misses.** If the article that answers a question is not in the top-k after reranking, the model either declines or answers from a partial context. Context recall on the golden set is the direct measure of this.

**Cross-references.** Rules often say "see Article X". The pipeline does not follow these references, so multi-hop answers depend on both articles being retrieved independently.

**Faithful is not the same as correct.** Faithfulness measures whether the answer matches the retrieved text, not whether it is right. A faithful answer built on the wrong passage (for example, the juvenile division's rule when the adult rule was asked about) scores well on faithfulness and is still wrong. Context precision and the division-conditional questions in the golden set exist to catch this, but not perfectly.

**Ruleset versioning.** The index holds one version of one ruleset. IBJJF revises its rules periodically; a production system would need versioned ingestion, a version filter at query time, and answers that state which version they cite.

**Evaluation coverage.** 30 hand-written questions do not cover the long tail of edge cases that come up at real events. The metrics are a regression signal for this set, not a guarantee.

**Security is out of scope.** The system ingests one trusted PDF. It does not defend against prompt injection in source documents or user queries, SSRF or untrusted document ingestion, or abuse of a public endpoint. Accepting user-supplied documents or exposing a public API would require input sanitization, isolation of retrieved content from instructions, rate limiting and authentication.

**Not an official source.** Answers are a reading aid. Refereeing decisions follow the official rulebook and the referees on the day.
