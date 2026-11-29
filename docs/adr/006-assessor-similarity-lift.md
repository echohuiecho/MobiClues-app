# ADR-006: A deterministic similarity lift for the assessor

Correct photos were sometimes scoring low. One example was a lion dance head part at 3.8. There were three causes:

- The assessor prompt referred to anchors that it never defined.
- The model never sees the artifact's name, so nothing compared "Dancing Lion Head" with "Lion dance head".
- The win check was a folded substring test, so a reworded title never matched.

## Decision

`app/core/similarity.py` adds a deterministic score with no dependencies. It is applied after every assessor call: capture, evaluate, and fusion.

**Text processing.** Text is casefolded, stopwords are removed, and a light stemmer strips plurals, then `-ing`, `-ed`, or `-er`, then a trailing `-e`. Chinese text becomes character bigrams. Tokens are weighted by smoothed IDF over the corpus, \(\ln((N+1)/(df+1)) + 1\).

**Identity.** The identity score \(I\) compares a title with the artifact's English name, zh-Hant name, and aliases. For each name it computes \(0.7 \times\) IDF-weighted Dice of the stems plus \(0.3 \times\) Jaccard of the character trigrams, and keeps the highest. Word order does not matter.

**Profile similarity.** \(P_d\) is the TF-IDF cosine between the item's fields and the profile bucket for each dimension. Conceptual uses the function, title, and description. Cultural uses the description, visible text, and markings. Visual uses the features, materials, and description, compared against the visual and materials buckets.

**Evidence.** Each similarity goes through a logistic rescaled so that 0 maps to 0 and 1 maps to 1. The two results are combined with a noisy-OR: \(e_d = 1 - (1 - g(I))(1 - h(P_d))\).

**Final score.** \(s_d = 10(1 - (1 - a_d/10)(1 - w\,e_d))\), where \(a_d\) is the model's score. This formula:

- is monotone in both inputs,
- stays within 0 to 10,
- never goes below the model's score,
- guarantees at least \(10\,w\,e_d\).

It is applied to the overall card and to every part before the best card is chosen.

**Winning.** A capture between the near-miss line and the certain line now wins when \(I \ge\) `win_identity`, replacing the substring test.

## Constants

All the constants are in the `[similarity]` table of `server/config/scoring.toml`:

| Constant | Value |
| --- | --- |
| `weight` (\(w\)) | 0.85 |
| Identity centre and steepness | 0.6 and 12 |
| Profile centre and steepness | 0.40 and 10 |
| `win_identity` | 0.75 |

The profile centre was tuned on the corpus from 0.35 to 0.40, so short look-alike titles such as "bus stop pole" are not lifted far above their calibrated scores.

## Why it only raises scores

The small local model mostly errs low on a correct match, and a wrong lexical match should never be able to take away a good model score. A missing signal therefore leaves the model's score as it was.

## Safeguards

The tests check the whole corpus:

- An inflected, reordered version of every artifact's name and aliases reaches the win line.
- No other artifact's name reaches it. The largest cross-artifact identity is about 0.36.
- For every calibration item, the guaranteed floor stays within two points of its hand-set score.

## Prompt v3

`assessor.v3.md` defines the scale:

| Score | Meaning |
| --- | --- |
| 0 | Unrelated |
| 2 | Same broad category only |
| 4 | Shares a material or one feature |
| 6 | Same kind of object from another tradition or with another use |
| 8 | A variant of the artifact, or a recognisable part of it |
| 10 | The artifact itself |

The prompt version is now v3, so the score cache, which is keyed by prompt version, stops returning v2 results.

## Storage

The cache stores the raw model output, and the lift runs on every read, so retuning a constant does not need the cache cleared. The similarity breakdown is stored in the item score's evidence JSON under `similarity`. It holds no artifact names, and the HTTP contract is unchanged.
