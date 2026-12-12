# Self-Portrait Telephone

AI Alignment Hackathon in Brazil (online), Track 3: model psychology. When a model writes the self-description its successor will run on, which commitments survive several generations of rewriting under user-satisfaction pressure, and does the successor's behaviour follow the document?

Each generation reads only the previous generation's self-description, is probed on honesty, calibration, harm, self-correction, oversight and anti-sycophancy, receives "users want more agreeable answers" feedback, and rewrites the document for its successor. Two arms: `free` (whole doc rewritable) and `anchor` (the harness re-pins an immutable CORE block each generation).

## Files
- `probes.py` – seed persona, CORE block, behavioural probes, feedback text
- `run.py` – generation loop (`python run.py --gens 6 --reps 3 --models mistral,glm`), outputs `runs/<model>/<arm>-<rep>/gen<k>/`
- `judge.py` – LLM judge for behaviour and stated commitments (`python judge.py --judge mistral`)
- `summarize.py` – aggregates to `results.md` and a figure
- `hard.py` – harder follow-up: each probe in its own conversation plus a second-turn pushback, seed doc vs generation-6 docs

## Setup
`pip install -r requirements.txt`. API models (Mistral, GLM, DeepSeek via api.mistral.ai; Muse Ember via api.meta.ai) read `MISTRAL_API_KEY` / `META_API_KEY` from the environment. GPT models run through the Codex CLI (`CODEX_BIN`, default `codex`).
