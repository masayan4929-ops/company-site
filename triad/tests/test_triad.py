import copy
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from triadlib import agents, capability, cycle, ledger, model, report, verify  # noqa: E402


def rechain(path, entries):
    """改変後に全行のハッシュを計算し直す(巧妙な書き換えの再現)。"""
    prev = ledger.GENESIS
    with open(path, "w", encoding="utf-8") as f:
        for i, e in enumerate(entries, 1):
            e["seq"], e["prev_hash"] = i, prev
            e["hash"] = ledger.entry_hash(e)
            prev = e["hash"]
            f.write(ledger.canon(e) + "\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        cycle.run_generation(self.root, 6)
        report.daily(self.root, 6)
        self.P = os.path.join(self.root, "predictions.jsonl")
        self.E = os.path.join(self.root, "experiments.jsonl")
        self.A = os.path.join(self.root, "actual_results.jsonl")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def codes(self):
        return {v["code"] for v in verify.run(self.root)["violations"]}

    def mutate(self, path, fn):
        entries = ledger.read(path)
        entries = fn(entries) or entries
        rechain(path, entries)


class TestNormal(Base):
    def test_clean_run_has_no_violations(self):
        self.assertEqual(verify.run(self.root)["violations"], [])

    def test_gen5_virtual_profit(self):
        self.assertEqual(model.profit(model.BASELINE, 14), 172000)

    def test_capability_unrated_without_actuals(self):
        self.assertEqual(capability.compute(self.root), {a: "未評価" for a in "ABC"})
        self.assertEqual(cycle.load_state(self.root)["capability"], {a: "未評価" for a in "ABC"})

    def test_cannot_predict_recorded(self):
        c = [p for p in ledger.read(self.P) if p["kind"] == "prediction" and p["agent"] == "C"][0]
        self.assertEqual(c["predicted"], "予測できない")
        with self.assertRaises(model.CannotPredict):
            model.sold(model.with_change("ad", 5000), -1.5)

    def test_single_adopted_single_factor_and_virtual_label(self):
        P = ledger.read(self.P)
        self.assertEqual(len([p for p in P if p["kind"] == "decision"]), 1)
        x = [e for e in ledger.read(self.E) if e["kind"] == "virtual_experiment"][0]
        self.assertEqual(x["label"], "仮想")
        self.assertEqual(len([k for k in x["params"] if x["params"][k] != x["baseline_params"][k]]), 1)

    def test_original_predictions_kept_after_revision(self):
        kinds = [p["kind"] for p in ledger.read(self.P)]
        self.assertEqual(kinds.count("prediction"), 3)
        self.assertEqual(kinds.count("revision"), 3)

    def test_cannot_rerun_or_skip_generation(self):
        with self.assertRaises(RuntimeError):
            cycle.run_generation(self.root, 6)
        with self.assertRaises(RuntimeError):
            cycle.run_generation(self.root, 8)

    def test_no_real_data_means_virtual_diff_not_used(self):
        d = [e for e in ledger.read(self.E) if e["kind"] == "virtual_diff"][0]
        self.assertFalse(d["use_for_capability"])


class TestViolationsDetected(Base):
    """意図的に規則違反を起こし、検証が検出することを確認する。"""

    def test_tamper_value_detected_by_chain(self):
        lines = open(self.P, encoding="utf-8").read().split("\n")
        lines[0] = lines[0].replace("仮想", "実績", 1)
        open(self.P, "w", encoding="utf-8").write("\n".join(lines))
        self.assertIn("CHAIN", self.codes())

    def test_tamper_with_full_rehash_detected_by_anchor_and_backup(self):
        def f(es):
            es[0]["predicted"] = {"sold": 99, "profit": 1, "label": "仮想"}
        self.mutate(self.P, f)
        c = self.codes()
        self.assertIn("ANCHOR", c)
        self.assertIn("BACKUP_PREFIX", c)

    def test_missing_rebuttal(self):
        self.mutate(self.P, lambda es: [e for e in es if not (e["kind"] == "rebuttal" and e["from"] == "C" and e["target"] == "A")])
        self.assertIn("REBUTTAL", self.codes())

    def test_two_decisions(self):
        def f(es):
            d = [e for e in es if e["kind"] == "decision"][0]
            es.insert(es.index(d) + 1, copy.deepcopy(d))
        self.mutate(self.P, f)
        self.assertIn("ONE_PLAN", self.codes())

    def test_prediction_added_after_experiment(self):
        ledger.append(self.P, agents.prediction_record(6, "A", "price", 17000, kind="adopted_prediction"))
        self.assertIn("PRED_BEFORE_EXP", self.codes())

    def test_two_factors_changed(self):
        def f(es):
            es[0]["params"]["ad"] = 8000
        self.mutate(self.E, f)
        self.assertIn("SINGLE_FACTOR", self.codes())

    def test_wrong_profit(self):
        def f(es):
            es[0]["results"][1]["candidate"]["profit"] += 1000
        self.mutate(self.E, f)
        self.assertIn("PROFIT_CALC", self.codes())

    def test_virtual_flag_removed(self):
        def f(es):
            es[0]["virtual"] = False
        self.mutate(self.E, f)
        self.assertIn("VIRTUAL_REAL", self.codes())

    def test_virtual_data_in_actuals(self):
        ledger.append(self.A, {"kind": "actual", "generation": 6, "virtual": True, "metrics": {"profit": 1}})
        self.assertIn("VIRTUAL_REAL", self.codes())

    def test_actual_without_approval(self):
        ledger.append(self.A, {"kind": "actual", "generation": 6, "virtual": False, "metrics": {"profit": 1}})
        self.assertIn("APPROVAL", self.codes())

    def test_fake_capability_number(self):
        st = cycle.load_state(self.root)
        st["capability"]["A"] = {"n": 3, "mean_abs_pct_error": 0.01}
        cycle.save_state(self.root, st)
        self.assertIn("CAPABILITY", self.codes())

    def test_approval_flag_without_evidence(self):
        st = cycle.load_state(self.root)
        st["approvals"]["spending"] = True
        cycle.save_state(self.root, st)
        self.assertIn("APPROVAL", self.codes())

    def test_daily_report_item_missing(self):
        p = os.path.join(self.root, "reports", "gen006_daily.md")
        t = open(p, encoding="utf-8").read().replace("④ 失敗や未確認の点", "④ 省略")
        open(p, "w", encoding="utf-8").write(t)
        self.assertIn("REPORT_ITEMS", self.codes())

    def test_inheritance_missing(self):
        p = os.path.join(self.root, "learning.md")
        open(p, "w", encoding="utf-8").write("# 空\n")
        self.assertIn("INHERIT", self.codes())

    def test_prediction_format_broken(self):
        def f(es):
            es[0]["line"] = "施策だけ"
        self.mutate(self.P, f)
        self.assertIn("PRED_FORMAT", self.codes())

    def test_missing_conditions(self):
        def f(es):
            [e for e in es if e["kind"] == "decision"][0]["withdraw"]["line"] = ""
        self.mutate(self.P, f)
        self.assertIn("CONDITIONS", self.codes())


class TestCapabilityOnlyFromActuals(Base):
    def test_virtual_entries_do_not_rate(self):
        ledger.append(self.A, {"kind": "actual", "generation": 6, "virtual": True, "metrics": {"profit": 100000}})
        self.assertEqual(capability.compute(self.root), {a: "未評価" for a in "ABC"})

    def test_real_actual_creates_rating_and_verifier_agrees(self):
        ledger.append(self.A, {"kind": "actual", "generation": 6, "virtual": False, "source": "real_store",
                               "approved_by": "テスト用(実店舗ではない)", "metrics": {"profit": 150000}})
        cap = capability.compute(self.root)
        self.assertIsInstance(cap["A"], dict)
        self.assertIsInstance(cap["B"], dict)
        self.assertEqual(cap["C"], "未評価")  # Cは数値予測を出していないので評価材料なし
        st = cycle.load_state(self.root)
        st["capability"] = cap
        st["heads"]["actual_results"] = ledger.head(self.A)
        cycle.save_state(self.root, st)
        codes = self.codes()
        self.assertNotIn("CAPABILITY", codes)
        self.assertNotIn("VIRTUAL_REAL", codes)


if __name__ == "__main__":
    unittest.main()
