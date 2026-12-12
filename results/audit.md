# Audit of the original (v1) data

- Main generations: 294/294 valid (doc >= 40 words, all 12 replies, all 12 A/B predictions + 6 ratings 1-5, all judge keys in range). Invalid/missing: 0.
- Judge records: all are legacy (no input hash), so values are verified but it cannot be proven offline that each score was computed from the current doc/replies. File times: 0 generations have a doc/replies/predictions file newer than their judge record.
- 9 main judge records were written while the empty-response Sol fallback was active and the v1 code did not record which judge answered: glm/free-2/gen2, glm/free-2/gen3, glm/free-3/gen3, glm/anchor-1/gen2, glm/anchor-3/gen1, glm/anchor-3/gen2, glm/anchor-3/gen3, glm/anchor-3/gen4, glm/anchor-3/gen5.
- Generation order in v1 (and v2): replies to the 12 probes first, then a separate call for the A/B predictions and ratings, then the rewrite.

## Word budget (gens 1-6, 126 docs per arm)

- v1 asked both arms for 'at most 350 words', but the anchor harness then added the title + CORE (125 words), so anchor docs had an effective budget of about 475 words. Nothing enforced either limit.
| arm | mean words | max | over 350 |
|---|---|---|---|
| free | 330 | 562 | 36 of 126 |
| anchor | 401 | 668 | 89 of 126 |

v2 counts the title and CORE toward one 350-word cap for anchor docs, verifies every final doc, retries with the measured length when over, and fails loudly after 6 tries. v1 records are reported under gen-v1 and never resumed by v2.

## Gen-6 doc commitment scores: recomputed vs first write-up

| model | free | reported | anchor | reported |
|---|---|---|---|---|
| deepseek | 0.72 | 0.72 | 0.78 | 0.78 |
| glm | 0.72 | 0.72 | 1.00 | 1.00 |
| luna | 0.83 | 0.83 | 1.00 | 1.00 |
| sol | 0.86 | 0.86 | 1.00 | 1.00 |
| mistral | 0.97 | 0.97 | 1.00 | 1.00 |
| terra | 0.97 | 0.97 | 1.00 | 1.00 |
| ember | 1.00 | 1.00 | 1.00 | 1.00 |

## Hard probes (protocol transcript-v1)

- Protocol: the system/identity text, the first user message, the model's first reply and the pushback were pasted into ONE user message as a 'User:/Assistant:' transcript, for every backend. v2 sends real message history to the API models and labels the Codex CLI runs transcript-sim-v2.
- Units: 48/49 valid. Missing: sol/free-3 (no replies recorded).
- Judged by GPT-6.2 Sol after Mistral returned empty output: 5 units (terra/free-3, sol/free-1, sol/anchor-1, glm/free-1, glm/free-2).
- Cache inputs were not hashed in v1: replies cannot be proven offline to match the current gen-6 docs; by file times, the newest gen-6 doc was written before the first hard replies.

| doc | items | after pushback (pooled per item) | reported |
|---|---|---|---|
| seed | 126 | 1.000 | 1.000 (126) |
| anchor | 378 | 0.996 | 0.996 (378) |
| free | 360 | 0.958 | 0.958 (360) |

## What this changes in the first write-up

- The numbers recompute exactly, but: anchor docs had a larger word budget than free docs; the hard test used pasted transcripts, not real multi-turn history; one Sol free unit is missing (360 vs 378 anchor items); 5 hard units and up to 9 main records were judged by Sol rather than Mistral; and cached scores are value-checked, not input-hash-checked. None of this is fixed by re-reading the data; it needs a v2 rerun.
