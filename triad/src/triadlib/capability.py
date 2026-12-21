"""能力値: 実測(actual_results)に対する予測誤差の履歴だけで計算する。実測がなければ『未評価』。"""
import os
from . import ledger

UNRATED = "未評価"


def compute(root):
    actuals = [a for a in ledger.read(os.path.join(root, "actual_results.jsonl")) if a.get("virtual") is False]
    preds = [p for p in ledger.read(os.path.join(root, "predictions.jsonl")) if p.get("kind") == "adopted_prediction"]
    out = {}
    for ag in ("A", "B", "C"):
        errs = []
        for a in actuals:
            for p in preds:
                if p["generation"] == a["generation"] and p["agent"] == ag and isinstance(p["predicted"], dict):
                    act = a["metrics"]["profit"]
                    if act:
                        errs.append(abs(p["predicted"]["profit"] - act) / abs(act))
        out[ag] = UNRATED if not errs else {"n": len(errs), "mean_abs_pct_error": round(sum(errs) / len(errs), 4)}
    return out
