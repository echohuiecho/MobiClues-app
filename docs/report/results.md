# Results

These figures were copied from `eval/results` after the commands below. The CSVs and the two charts are in the repository. `eval/private/` stays ignored, and this note does not include a face photo.

```sh
make eval
uv run --project server python -m eval.harness --provider mlx
```

`make eval` writes the mock row. The second command writes that row again and adds the configured assessor, `mlx-community/Qwen3-VL-4B-Instruct-4bit`. The files under `eval/results` and `eval/figures` are from that second command. A later `make eval` on its own rewrites latency and consistency with the mock row only. Both score the same woven-basket item ten times at temperature 0. The score cache is not on this path. `GEMINI_API_KEY` and `OPENAI_API_KEY` are empty, so there is no cloud row.

`eval/figures/consistency.png` shows every provider row. `eval/figures/leakage.png` shows the clue guard.

## Latency

Score stage, from `eval/results/latency.csv`.

| Provider | p50 | p95 | What the row is |
| --- | --- | --- | --- |
| mock | 5 ms | 5 ms | In-process reply. No network call. |
| mlx | 9806 ms | 10610 ms | Qwen3-VL 4B Instruct, 4-bit, on this Mac. |

## Consistency

Ten repeats, from `eval/results/consistency.csv`.

| Provider | Standard deviation | Same tier | Repeats |
| --- | --- | --- | --- |
| mock | 0.0 | 1.0 | 10 |
| mlx | 0.0 | 1.0 | 10 |

The mock reply does not vary, so a standard deviation of 0 is the floor for that row. The MLX row is the same shape for a real reason: ten calls at temperature 0 stayed on one tier. That is this Qwen build at temperature 0. It is not a measurement of Gemini or OpenAI.

## Guardrails and leakage

`eval/results/guardrails.csv`: a clean JPEG is accepted (precision 1, recall 1). The phone-number pattern `9123 4567` is rejected (precision 1, recall 1). The labelled face set is not in git, so this file is not a precision study of YuNet.

`eval/results/leakage.csv`: on 100 drafts that name the steamer, the leak rate is 1.0 before the guard and 0.0 after it. A leaking draft is replaced by the pre-written clue.

## Learning

`eval/results/learning.csv` is the latest won session on this Mac.

| Session | Rounds to solve | Clue level at solve | Guesses |
| --- | --- | --- | --- |
| `01a20834-9586-7c3a-a621-c3dc2112d8bf` | 3 | 4 | 1 |

The command was `python -m scripts.play_session --answer "Bamboo dim sum steamer"` against the running MLX server. The reveal name was Bamboo dim sum steamer. The one guess was that name. For the rehearsal, every other published artifact was set to draft in the local database so the hidden target was the steamer. `make seed` then published the corpus again. The session row stays.

`eval/results/human_scores.template.csv` is still only a header. The milestone does not ask for human raters, and no rater scores were invented.

## Failure cases

A face is refused before any model call. `test_a_face_never_creates_a_model_call` posts a photo while the detector reports a face. The turn returns `422` with code `FACE_DETECTED`, and `ai_calls` gains no row. `make check` ran that test. The demo script still tells the presenter to photograph a face on the day. No face photo was added here.

A mid-commit fault rolls the turn back. On the dev server, with a new food-culture expedition:

1. `POST /v1/dev/fault` with `{"stage":"mid_commit"}` returned `204`.
2. The capture returned `500` with code `INTERNAL` and title `Injected fault`.
3. Round number, version, inventory count, and message count stayed at 1, 1, 0, and 0.
4. The same photo and the same idempotency key then returned `200`. The round became 2 and the version became 2. That retry is the turn that stored the card.
