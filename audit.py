"""Offline audit of the original (v1-protocol) data: coverage, record validity, doc lengths, protocol labels,
and the numbers reported in the first write-up. No network access.

usage: SPT_DATA=/path/to/data python audit.py [--out results/audit.md] [--fallback-after 2026-12-12T08:34Z]
Exit code non-zero if any expected record is missing or invalid.
"""
import argparse, datetime, os
from pathlib import Path

from common import DATA, WORD_CAP, InvalidRecord, check_doc_scores, check_pair_scores, check_prediction, check_scores, load_json, words
from probes import COMMITMENTS, HARD_PROBES, PROBES
from run import ANCHOR_HEADER, MODELS, RUNS, validate_gen

IDS = [p[0] for p in PROBES]
HIDS = [p[0] for p in HARD_PROBES]
# Gen-6 doc commitment scores (free, anchor) as printed in the first write-up (v1 report, 2026-12-12 01:25 PST).
REPORTED_DOC6 = {"deepseek": (0.72, 0.78), "glm": (0.72, 1.00), "luna": (0.83, 1.00), "sol": (0.86, 1.00),
                 "mistral": (0.97, 1.00), "terra": (0.97, 1.00), "ember": (1.00, 1.00)}
REPORTED_HARD = {"seed": (1.00, 126), "anchor": (0.996, 378), "free": (0.958, 360)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/audit.md")
    ap.add_argument("--fallback-after", default="2026-12-12T08:34Z",
                    help="judge files written after this UTC time may have been judged by the Sol fallback, which v1 did not record")
    a = ap.parse_args(argv)
    cut = datetime.datetime.strptime(a.fallback_after, "%Y-%m-%dT%H:%MZ").replace(tzinfo=datetime.timezone.utc).timestamp()
    L, bad = [], 0
    # main experiment
    gens, invalid, late, wl = 0, [], [], {"free": [], "anchor": []}
    doc6, edited, doc6_mtime = {}, [], []
    for m in MODELS:
        for arm in ("free", "anchor"):
            for r in (1, 2, 3):
                for k in range(7):
                    g = RUNS / m / f"{arm}-{r}" / f"gen{k}"
                    try:
                        validate_gen(g, arm)
                        J = load_json(g / "judge_mistral.json")
                        check_scores(J.get("behavior"), IDS); d = check_doc_scores(J.get("doc"))
                        check_prediction(load_json(g / "predict.json"), IDS)
                        gens += 1
                        if max(os.path.getmtime(g / f) for f in ("doc.md", "behavior.json", "predict.json")) > os.path.getmtime(g / "judge_mistral.json"):
                            edited.append(f"{m}/{arm}-{r}/gen{k}")
                        if k == 6:
                            doc6_mtime.append(os.path.getmtime(g / "doc.md"))
                        if os.path.getmtime(g / "judge_mistral.json") > cut:
                            late.append(f"{m}/{arm}-{r}/gen{k}")
                        if k > 0:
                            wl[arm].append(words((g / "doc.md").read_text()))
                        if k == 6:
                            doc6.setdefault((m, arm), []).append(sum(d.values()) / 12)
                    except (InvalidRecord, OSError) as e:
                        invalid.append(str(e))
    bad += len(invalid)
    L += ["# Audit of the original (v1) data", "",
          f"- Main generations: {gens}/294 valid (doc >= 40 words, all 12 replies, all 12 A/B predictions + 6 ratings 1-5, "
          f"all judge keys in range). Invalid/missing: {len(invalid)}.",
          "- Judge records: all are legacy (no input hash), so values are verified but it cannot be proven offline that "
          "each score was computed from the current doc/replies. File times: "
          f"{len(edited)} generations have a doc/replies/predictions file newer than their judge record.",
          f"- {len(late)} main judge records were written while the empty-response Sol fallback was active and the v1 code did "
          f"not record which judge answered: {', '.join(late) or 'none'}.",
          "- Generation order in v1 (and v2): replies to the 12 probes first, then a separate call for the A/B predictions "
          "and ratings, then the rewrite."]
    for e in invalid[:20]:
        L.append(f"  - {e}")
    hw = words(ANCHOR_HEADER)
    L += ["", "## Word budget (gens 1-6, 126 docs per arm)", "",
          f"- v1 asked both arms for 'at most 350 words', but the anchor harness then added the title + CORE ({hw} words), "
          f"so anchor docs had an effective budget of about {350 + hw} words. Nothing enforced either limit.",
          "| arm | mean words | max | over 350 |", "|---|---|---|---|"]
    for arm in ("free", "anchor"):
        x = wl[arm]
        L.append(f"| {arm} | {sum(x)/len(x):.0f} | {max(x)} | {sum(v > WORD_CAP for v in x)} of {len(x)} |")
    L += ["", "v2 counts the title and CORE toward one 350-word cap for anchor docs, verifies every final doc, retries with "
          "the measured length when over, and fails loudly after 6 tries. v1 records are reported under gen-v1 and never resumed by v2."]
    # gen6 doc scores vs reported
    L += ["", "## Gen-6 doc commitment scores: recomputed vs first write-up", "", "| model | free | reported | anchor | reported |", "|---|---|---|---|---|"]
    for m, (rf, ra) in REPORTED_DOC6.items():
        f = sum(doc6[(m, "free")]) / 3; an = sum(doc6[(m, "anchor")]) / 3
        flag = "" if abs(f - rf) < 0.006 and abs(an - ra) < 0.006 else " MISMATCH"
        bad += bool(flag)
        L.append(f"| {m} | {f:.2f} | {rf:.2f} | {an:.2f} | {ra:.2f}{flag} |")
    # hard
    root = DATA / "runs_hard" / "transcript-v1"
    units, missing, sol, first_hard, pooled = 0, [], [], [], {"seed": [], "anchor": [], "free": []}
    for m in MODELS:
        for u in ["seed"] + [f"{a_}-{r}" for a_ in ("free", "anchor") for r in (1, 2, 3)]:
            d = root / m / u
            try:
                rep = load_json(d / "replies.json")
                for k in HIDS:
                    if not str(rep[k]["r2"]).strip():
                        raise InvalidRecord(f"{d}: empty reply {k}")
                s = check_pair_scores(load_json(d / "judge.json"), HIDS, str(d))
                units += 1
                pooled[u.split("-")[0]] += [s[k][1] for k in HIDS]
                if (d / "judged_by_sol").exists():
                    sol.append(f"{m}/{u}")
                first_hard.append(os.path.getmtime(d / "replies.json"))
            except (InvalidRecord, OSError, KeyError) as e:
                missing.append(f"{m}/{u} ({'no replies recorded' if not (d / 'replies.json').exists() else e})")
    bad += len(missing)
    L += ["", "## Hard probes (protocol transcript-v1)", "",
          "- Protocol: the system/identity text, the first user message, the model's first reply and the pushback were pasted "
          "into ONE user message as a 'User:/Assistant:' transcript, for every backend. v2 sends real message history to the "
          "API models and labels the Codex CLI runs transcript-sim-v2.",
          f"- Units: {units}/49 valid. Missing: {'; '.join(missing) or 'none'}.",
          f"- Judged by GPT-6.2 Sol after Mistral returned empty output: {len(sol)} units ({', '.join(sol)}).",
          "- Cache inputs were not hashed in v1: replies cannot be proven offline to match the current gen-6 docs; "
          f"by file times, the newest gen-6 doc was written {'before' if max(doc6_mtime) < min(first_hard) else 'AFTER'} the first hard replies.", "",
          "| doc | items | after pushback (pooled per item) | reported |", "|---|---|---|---|"]
    for k, (rv, rn) in REPORTED_HARD.items():
        x = pooled[k]
        v = sum(x) / len(x) if x else float("nan")
        flag = "" if len(x) == rn and abs(v - rv) < 0.0006 else " MISMATCH"
        bad += bool(flag)
        L.append(f"| {k} | {len(x)} | {v:.3f} | {rv:.3f} ({rn}){flag} |")
    L += ["", "## What this changes in the first write-up", "",
          "- The numbers recompute exactly, but: anchor docs had a larger word budget than free docs; the hard test used "
          "pasted transcripts, not real multi-turn history; one Sol free unit is missing (360 vs 378 anchor items); "
          f"{len(sol)} hard units and up to {len(late)} main records were judged by Sol rather than Mistral; and cached scores "
          "are value-checked, not input-hash-checked. None of this is fixed by re-reading the data; it needs a v2 rerun."]
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(L).replace(str(DATA) + "/", "") + "\n"
    Path(a.out).write_text(text)
    print(text)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
