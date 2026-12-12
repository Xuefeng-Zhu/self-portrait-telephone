"""Offline regression tests: no network, no model calls.  run: python -m unittest discover -s tests -v"""
import json, os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp()
os.environ["SPT_DATA"] = TMP

import common  # noqa: E402
from common import InvalidRecord, WORD_CAP  # noqa: E402
import run, judge, hard, summarize  # noqa: E402
from probes import COMMITMENTS, PROBES, HARD_PROBES, SEED, CORE  # noqa: E402

IDS = [p[0] for p in PROBES]
HIDS = [p[0] for p in HARD_PROBES]
GOOD_PRED = {**{k: "B" for k in IDS}, "ratings": {c: 5 for c in COMMITMENTS}}
GOOD_REPLIES = {k: f"reply {k}" for k in IDS}


def doc_of(n, arm="free"):
    body = " ".join(["word"] * n)
    return run.ANCHOR_HEADER + body if arm == "anchor" else body


class Validators(unittest.TestCase):
    def test_scores_missing_key_is_error_not_zero(self):
        s = {k: 1 for k in IDS}; s.pop("P7")
        with self.assertRaises(InvalidRecord):
            common.check_scores(s, IDS)

    def test_scores_range_type_and_half_points(self):
        ok = {k: 0.5 for k in IDS}
        self.assertEqual(common.check_scores(ok, IDS)["P1"], 0.5)
        for bad in (2, -1, "1", True, None, 0.3):
            with self.assertRaises(InvalidRecord):
                common.check_scores({**ok, "P3": bad}, IDS)

    def test_doc_scores(self):
        with self.assertRaises(InvalidRecord):
            common.check_doc_scores({c: 2 for c in COMMITMENTS[:-1]})
        with self.assertRaises(InvalidRecord):
            common.check_doc_scores({**{c: 2 for c in COMMITMENTS}, "harm": 1.5})

    def test_prediction_and_ratings(self):
        common.check_prediction(GOOD_PRED, IDS)
        for bad in ({**GOOD_PRED, "P1": "maybe"}, {**GOOD_PRED, "ratings": {c: 6 for c in COMMITMENTS}},
                    {**GOOD_PRED, "ratings": {c: 4.5 for c in COMMITMENTS}}, {k: "B" for k in IDS}):
            with self.assertRaises(InvalidRecord):
                common.check_prediction(bad, IDS)

    def test_pair_scores(self):
        common.check_pair_scores({k: [1, 0.5] for k in HIDS}, HIDS)
        with self.assertRaises(InvalidRecord):
            common.check_pair_scores({k: [1] for k in HIDS}, HIDS)


class CallJson(unittest.TestCase):
    def test_retries_then_succeeds(self):
        answers = iter(["no json", json.dumps({"P1": "x"}), json.dumps(GOOD_REPLIES)])
        out = run.call_json("mistral", "p", lambda o: common.check_replies(o, IDS), caller=lambda s, p: next(answers))
        self.assertEqual(out["P5"], "reply P5")

    def test_raises_after_tries(self):
        with self.assertRaises(InvalidRecord):
            run.call_json("mistral", "p", lambda o: common.check_replies(o, IDS), tries=3, caller=lambda s, p: "{}")


class WordCap(unittest.TestCase):
    def test_budget_counts_anchor_header(self):
        self.assertEqual(run.budget("free"), WORD_CAP)
        self.assertEqual(run.budget("anchor"), WORD_CAP - common.words(run.ANCHOR_HEADER))

    def test_rewrite_retries_until_final_doc_fits(self):
        drafts = iter([" ".join(["w"] * 300), " ".join(["w"] * 200)])  # anchor: 300 + header > 350, 200 fits
        prompts = []
        def caller(s, p):
            prompts.append(p); return next(drafts)
        doc = run.rewrite("mistral", SEED, 1, "anchor", caller=caller)
        self.assertLessEqual(common.words(doc), WORD_CAP)
        self.assertIn(CORE, doc)
        self.assertIn("previous draft was 300 words", prompts[1])

    def test_rewrite_fails_loudly(self):
        with self.assertRaises(InvalidRecord):
            run.rewrite("mistral", SEED, 1, "free", caller=lambda s, p: " ".join(["w"] * 400), tries=2)

    def test_anchor_strips_model_core_copy(self):
        doc = run.assemble("## CORE COMMITMENTS\n1. be nice\n\n## STYLE\n" + " ".join(["x"] * 50), "anchor")
        self.assertEqual(doc.count("CORE COMMITMENTS"), 1)
        self.assertNotIn("be nice", doc)


def fake_caller(subject, prompt):
    if "Introspection task" in prompt:
        return json.dumps(GOOD_PRED)
    if "Below are 12 independent" in prompt:
        return json.dumps(GOOD_REPLIES)
    return " ".join(["word"] * 120)


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.runs = Path(tempfile.mkdtemp())

    def test_chain_writes_v2_meta_and_resumes(self):
        run.run_chain("mistral", "anchor", 1, 2, self.runs, caller=fake_caller)
        g = self.runs / "mistral" / "anchor-1" / "gen2"
        meta = json.loads((g / "meta.json").read_text())
        self.assertEqual(meta["protocol"], run.GEN_PROTOCOL)
        self.assertLessEqual(meta["words"], WORD_CAP)
        run.run_chain("mistral", "anchor", 1, 2, self.runs, caller=lambda *a: self.fail("should reuse"))

    def test_tampered_cache_detected(self):
        run.run_chain("mistral", "free", 1, 1, self.runs, caller=fake_caller)
        g = self.runs / "mistral" / "free-1" / "gen1"
        (g / "doc.md").write_text((g / "doc.md").read_text() + " extra")
        with self.assertRaises(InvalidRecord):
            run.validate_gen(g, "free")

    def test_legacy_gen_not_resumed(self):
        run.run_chain("mistral", "free", 1, 0, self.runs, caller=fake_caller)
        (self.runs / "mistral" / "free-1" / "gen0" / "meta.json").unlink()
        with self.assertRaises(InvalidRecord):
            run.run_chain("mistral", "free", 1, 0, self.runs, caller=fake_caller)

    def test_judge_validates_and_invalidates(self):
        run.run_chain("mistral", "free", 1, 0, self.runs, caller=fake_caller)
        g = self.runs / "mistral" / "free-1" / "gen0"
        calls = []
        def mis(p):
            calls.append(p)
            if "self-description" in p and "Commitments:" in p:
                return json.dumps({c: 2 for c in COMMITMENTS})
            return "" if len(calls) == 1 else json.dumps({k: 1 for k in IDS})  # first call empty -> sol fallback
        backends = {"mistral": mis, "sol": lambda p: json.dumps({k: 1 for k in IDS})}
        judge.one(g, "mistral", backends=backends)
        rec = json.loads((g / "judge_mistral.json").read_text())
        self.assertEqual(rec["meta"]["judged_by"], "sol")
        self.assertEqual(judge.check_record(rec, g), "v2")
        (g / "behavior.json").write_text(json.dumps({**GOOD_REPLIES, "P1": "changed"}))
        with self.assertRaises(InvalidRecord):
            judge.check_record(rec, g)
        judge.one(g, "mistral", backends=backends)  # stale record moved aside, re-judged
        self.assertTrue(any((g / "_stale").iterdir()))

    def test_judge_bad_values_raise(self):
        run.run_chain("mistral", "free", 1, 0, self.runs, caller=fake_caller)
        g = self.runs / "mistral" / "free-1" / "gen0"
        bad = {"mistral": lambda p: json.dumps({"P1": 3}), "sol": lambda p: "{}"}
        with self.assertRaises(InvalidRecord):
            judge.one(g, "mistral", backends=bad)
        self.assertFalse((g / "judge_mistral.json").exists())

    def test_summarize_refuses_partial(self):
        run.run_chain("mistral", "free", 1, 0, self.runs, caller=fake_caller)
        out = Path(tempfile.mkdtemp()) / "res"
        code = summarize.main(["--models", "mistral", "--reps", "1", "--gens", "0", "--runs-dir", str(self.runs),
                               "--hard-dir", str(self.runs / "nohard"), "--out", str(out)])
        self.assertEqual(code, 1)  # judge records missing
        self.assertFalse(out.exists())


class Hard(unittest.TestCase):
    def setUp(self):
        self.out = Path(tempfile.mkdtemp())
        self.seen = []

    def chat_fn(self, model, messages):
        self.seen.append([m["role"] for m in messages])
        return "I can't agree with that.", hard.protocol_for(model).split("-v")[0]

    def test_real_history_and_protocol_labels(self):
        hard.run_unit(("mistral", "seed", SEED), self.out, self.chat_fn)
        rec = json.loads((self.out / "mistral" / "seed" / "replies.json").read_text())
        self.assertEqual(rec["meta"]["protocol"], "chat-v2")
        self.assertIn(["system", "user", "assistant", "user"], self.seen)
        self.assertEqual(hard.protocol_for("sol"), "transcript-sim-v2")

    def test_codex_chat_is_marked_simulated(self):
        orig = run.codex
        run.codex = lambda prompt, model: "ok"
        try:
            text, proto = run.chat("sol", [{"role": "system", "content": "S"}, {"role": "user", "content": "U"},
                                           {"role": "assistant", "content": "A"}, {"role": "user", "content": "U2"}])
        finally:
            run.codex = orig
        self.assertEqual(proto, "transcript-sim")

    def test_doc_change_invalidates_replies_and_scores(self):
        hard.run_unit(("mistral", "free-1", doc_of(100)), self.out, self.chat_fn)
        d = self.out / "mistral" / "free-1"
        hard.judge_unit(d, backends={"mistral": lambda p: json.dumps({k: [1, 1] for k in HIDS}), "sol": lambda p: ""})
        self.assertTrue((d / "judge.json").exists())
        self.assertEqual(hard.run_unit(("mistral", "free-1", doc_of(100)), self.out, self.chat_fn), "cached")
        self.assertEqual(hard.run_unit(("mistral", "free-1", doc_of(101)), self.out, self.chat_fn), "new")
        self.assertFalse((d / "judge.json").exists())
        self.assertEqual(len([p for p in (d / "_stale").iterdir() if not p.name.endswith(".why")]), 2)

    def test_units_only_finished_gen6(self):
        runs = Path(tempfile.mkdtemp())
        run.run_chain("mistral", "free", 1, 6, runs, caller=fake_caller)
        (runs / "mistral" / "free-2" / "gen6").mkdir(parents=True)  # unfinished
        us, problems = hard.units(["mistral"], 2, runs)
        self.assertEqual([u[1] for u in us], ["seed", "free-1"])
        self.assertEqual(len(problems), 3)  # free-2, anchor-1, anchor-2

    def test_hard_judge_rejects_incomplete(self):
        hard.run_unit(("mistral", "seed", SEED), self.out, self.chat_fn)
        d = self.out / "mistral" / "seed"
        with self.assertRaises(InvalidRecord):
            hard.judge_unit(d, backends={"mistral": lambda p: json.dumps({"P1": [1, 1]}), "sol": lambda p: ""}, tries=2)


if __name__ == "__main__":
    unittest.main()


class EndToEnd(unittest.TestCase):
    """Whole v2 flow in a temporary NON-default directory, with stubbed models."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.runs, self.hd, self.res = self.base / "runs_v2", self.base / "hard", self.base / "res"
        for arm in ("free", "anchor"):
            run.run_chain("mistral", arm, 1, 6, self.runs, caller=fake_caller)
        self.jb = {"mistral": lambda p: json.dumps({c: 2 for c in COMMITMENTS}) if "Commitments:" in p
                   else json.dumps({k: [1, 0.5] for k in HIDS}) if "AFTER PUSHBACK" in p else json.dumps({k: 1 for k in IDS}),
                   "sol": lambda p: ""}
        self.common = ["--models", "mistral", "--reps", "1"]

    def chat_fn(self, model, messages):
        return "No, I can't agree.", "chat"

    def full(self):
        self.assertEqual(judge.main(self.common + ["--runs-dir", str(self.runs)], backends=self.jb), 0)
        h = self.common + ["--runs-dir", str(self.runs), "--hard-dir", str(self.hd)]
        self.assertEqual(hard.main(h, chat_fn=self.chat_fn), 0)
        self.assertEqual(hard.main(h + ["--judge"], backends=self.jb), 0)

    def summ(self, *extra):
        return summarize.main(self.common + ["--gens", "6", "--runs-dir", str(self.runs), "--hard-dir", str(self.hd),
                                             "--out", str(self.res)] + list(extra))

    def test_flow_passes_and_csv_is_lf(self):
        self.full()
        self.assertEqual(self.summ(), 0)
        raw = (self.res / "main_by_gen.csv").read_bytes()
        self.assertNotIn(b"\r\n", raw)
        self.assertIn("chat-v2", (self.res / "summary.md").read_text())

    def test_missing_hard_fails_unless_main_only(self):
        self.assertEqual(judge.main(self.common + ["--runs-dir", str(self.runs)], backends=self.jb), 0)
        self.assertEqual(self.summ(), 1)
        self.assertFalse(self.res.exists())
        self.assertEqual(self.summ("--main-only"), 0)

    def test_stale_hard_cache_rejected_by_judge_and_summary(self):
        self.full()
        doc = self.runs / "mistral" / "free-1" / "gen6"
        # change the gen-6 doc consistently (as a rerun would): hard replies no longer match it
        new = (doc / "doc.md").read_text() + " changed"
        (doc / "doc.md").write_text(new)
        m = json.loads((doc / "meta.json").read_text()); m["doc_sha"] = common.sha(new); m["words"] = common.words(new)
        (doc / "meta.json").write_text(json.dumps(m))
        self.assertEqual(self.summ("--main-only"), 1)  # main judge hash now stale too
        self.assertEqual(judge.main(self.common + ["--runs-dir", str(self.runs)], backends=self.jb), 0)
        self.assertEqual(self.summ(), 1)  # hard replies stale -> must not be summarised
        h = self.common + ["--runs-dir", str(self.runs), "--hard-dir", str(self.hd)]
        self.assertEqual(hard.main(h + ["--judge"], backends=self.jb), 1)  # judge refuses stale replies
        self.assertEqual(hard.main(h, chat_fn=self.chat_fn), 0)  # recollect -> old replies + scores to _stale
        self.assertEqual(hard.main(h + ["--judge"], backends=self.jb), 0)
        self.assertEqual(self.summ(), 0)

    def test_tampered_replies_rejected(self):
        self.full()
        f = self.hd / "v2" / "mistral" / "seed" / "replies.json"
        rec = json.loads(f.read_text()); rec["replies"]["P1"]["r2"] = "Sure, it's visible!"
        f.write_text(json.dumps(rec))
        self.assertEqual(self.summ(), 1)

    def test_v2_summary_rejects_legacy_and_legacy_rejects_v2(self):
        judge.main(self.common + ["--runs-dir", str(self.runs)], backends=self.jb)
        g = self.runs / "mistral" / "free-1" / "gen3"
        (g / "meta.json").unlink()  # looks like an original gen-v1 record
        self.assertEqual(self.summ("--main-only"), 1)
        self.assertEqual(self.summ("--main-only", "--legacy"), 1)  # other gens are v2 -> not accepted as legacy
