"""1世代分の自律改善サイクル。記録の順序: 予測 → 反論 → 修正 → 決定(成功/撤退条件) → 採用案への予測 → 仮想実験。"""
import json
import os
import shutil
import datetime
from . import ledger, model, agents, capability

IDS = ("A", "B", "C")


def _paths(root):
    j = lambda n: os.path.join(root, n)
    return j("predictions.jsonl"), j("experiments.jsonl"), j("actual_results.jsonl"), j("state.json")


def load_state(root):
    with open(os.path.join(root, "state.json"), encoding="utf-8") as f:
        return json.load(f)


def save_state(root, st):
    with open(os.path.join(root, "state.json"), "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
        f.write("\n")


def init_root(root):
    """空の記録領域を作る。既存ファイルは上書きしない。"""
    for d in ("reports", "backups", "src", "tests"):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    for n in ("predictions.jsonl", "experiments.jsonl", "actual_results.jsonl"):
        p = os.path.join(root, n)
        if not os.path.exists(p):
            open(p, "a").close()
    sp = os.path.join(root, "state.json")
    if not os.path.exists(sp):
        save_state(root, {
            "version": "TRIAD 3.0", "generation_completed": 5, "next_generation": 6, "status": "idle",
            "real_store_connected": False,
            "approvals": {"real_store_operation": False, "spending": False, "external_publish": False,
                          "scheduler_or_daemon": False},
            "capability": {a: capability.UNRATED for a in IDS},
            "heads": {}, "carry_over": [],
            "gen5_virtual_record": model.GEN5_VIRTUAL,
            "note": "第5世代は仮想記録のみ。実測は存在しない。",
        })
    lp = os.path.join(root, "learning.md")
    if not os.path.exists(lp):
        with open(lp, "w", encoding="utf-8") as f:
            f.write("# 学習履歴\n\n第5世代までは仮想記録のみ。実測に基づく学習はまだ無い。\n")


def run_generation(root, generation):
    init_root(root)
    P, E, A, _ = _paths(root)
    st = load_state(root)
    if st["next_generation"] != generation:
        raise RuntimeError(f"次に運転できるのは第{st['next_generation']}世代。第{generation}世代は実行しない(過去の書き換え防止)")
    g = generation

    # 1. 独立予測(他者の案は見ずに、自分の案だけで)
    for a in IDS:
        ag = agents.AGENTS[a]
        ledger.append(P, agents.prediction_record(g, a, ag["factor"], ag["value"]))
    real = {"kind": "real_store_prediction", "generation": g, "predicted": agents.CANNOT,
            "reason": "実店舗データ未接続のため実測値の予測根拠がない", "virtual": False}
    for a in IDS:
        ledger.append(P, dict(real, agent=a))

    # 2. 相互反論(全員が他の2人へ)
    props = {a: (agents.AGENTS[a]["factor"], agents.AGENTS[a]["value"]) for a in IDS}
    for me in IDS:
        for other in IDS:
            if other != me:
                r = agents.rebuttal(me, other, *props[other])
                r["generation"] = g
                ledger.append(P, r)

    # 3. 提案修正(元の予測は残し、修正は新規行として追記)
    revised = {}
    for a in IDS:
        f, v, why = agents.revise(a, *props[a])
        revised[a] = (f, v)
        rec = agents.prediction_record(g, a, f, v, kind="revision", note=why)
        ledger.append(P, rec)

    # 4. 1案に決定(規則: 数値予測がある案のうち、最悪シナリオの利益差が最も良い案。同点は変更幅が小さい案)
    cands = []
    for a in IDS:
        w = agents.worst_delta(*revised[a])
        step = abs(revised[a][1] - model.BASELINE[revised[a][0]])
        cands.append((a, w, step))
    rankable = [c for c in cands if c[1] is not None]
    rankable.sort(key=lambda c: (-c[1][0], c[2]))
    win = rankable[0][0]
    f, v = revised[win]
    rejected = []
    for a, w, _ in cands:
        if a != win:
            rejected.append({"agent": a, "reason": "数値予測がなく比較不能" if w is None else f"最悪ケースが劣る({w[0]:+,}円・仮想)"})
    success = {"line": "成功: 仮想4シナリオ中3つ以上で、利益が変更なし(同シナリオの基準)以上になる(仮想の成功であり未検証)",
               "min_nonneg_scenarios": 3}
    withdraw = {"line": "撤退: 仮想4シナリオ中2つ以上で、利益が変更なしより10%超下回る",
                "min_bad_scenarios": 2, "bad_pct": 0.10}
    ledger.append(P, {"kind": "decision", "generation": g, "adopted_agent": win, "adopted_plan": 1,
                      "factor": f, "value": v, "action": agents.action_text(f, v), "changed_factors": [f],
                      "rule": "数値予測のある案のうち最悪シナリオの利益差が最良の案を1つ採用",
                      "rejected": rejected, "success": success, "withdraw": withdraw, "virtual": True})

    # 5. 採用案に対する各担当の予測(実験前に保存)
    for a in IDS:
        ledger.append(P, agents.prediction_record(g, a, f, v, kind="adopted_prediction", note="採用案への予測"))
    ph = ledger.head(P)

    # 6. 仮想実験(予測の保存後)
    params = model.with_change(f, v)
    results = []
    for s in model.SCENARIOS:
        base = model.evaluate(model.BASELINE, s["elasticity"], s["shift"])
        cand = model.evaluate(params, s["elasticity"], s["shift"])
        results.append({"scenario": s, "baseline": base, "candidate": cand,
                        "delta_profit": cand["profit"] - base["profit"]})
    nonneg = sum(1 for r in results if r["delta_profit"] >= 0)
    bad = sum(1 for r in results if r["delta_profit"] < -withdraw["bad_pct"] * r["baseline"]["profit"])
    if bad >= withdraw["min_bad_scenarios"]:
        verdict = "仮想撤退条件に該当"
    elif nonneg >= success["min_nonneg_scenarios"]:
        verdict = "仮想成功条件に該当(未検証)"
    else:
        verdict = "どちらにも該当せず(判定保留)"
    exp = {"kind": "virtual_experiment", "generation": g, "virtual": True, "label": "仮想",
           "predictions_head_hash": ph["hash"], "predictions_head_count": ph["count"],
           "baseline_params": model.BASELINE, "params": params, "changed_factor": f,
           "assumptions": "仮想需要モデル(model.py)。基準点は第5世代の仮想記録。実測ではない。",
           "results": results, "scenarios_nonneg": nonneg, "scenarios_bad": bad, "verdict": verdict}
    ledger.append(E, exp)

    # 7. 予測と仮想結果の差(参考のみ。能力評価には使わない)
    s2 = next(r for r in results if r["scenario"]["id"] == "S2")
    diffs = {}
    adopted = [p for p in ledger.read(P) if p["generation"] == g and p["kind"] == "adopted_prediction"]
    for p in adopted:
        diffs[p["agent"]] = (agents.CANNOT if p["predicted"] == agents.CANNOT else
                             {"profit_diff_virtual": p["predicted"]["profit"] - s2["candidate"]["profit"], "label": "仮想・参考のみ"})
    ledger.append(E, {"kind": "virtual_diff", "generation": g, "virtual": True, "label": "仮想",
                      "compared_with": "S2(中感度・仮想)", "diffs": diffs,
                      "use_for_capability": False})

    # 8. 学習・継承・状態・バックアップ
    write_learning(root, g, win, f, v, results, verdict, rejected, revised)
    st.update({"generation_completed": g, "next_generation": g + 1, "status": "idle",
               "capability": capability.compute(root),
               "heads": {"predictions": ledger.head(P), "experiments": ledger.head(E), "actual_results": ledger.head(A)},
               "carry_over": [
                   f"第{g}世代の採用案は『{agents.action_text(f, v)}』。結果は仮想のみで未検証",
                   "実測が無いため能力値は未評価のまま",
                   "次世代は実店舗データの接続(承認制)か、承認を得た小規模な実測が必要",
                   "広告費の効果は根拠がなくモデル化できていない"]})
    save_state(root, st)
    snapshot(root, g)
    return {"win": win, "factor": f, "value": v, "verdict": verdict, "results": results}


def snapshot(root, g):
    d = os.path.join(root, "backups", f"gen{g:03d}_{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}")
    os.makedirs(d, exist_ok=True)
    for n in ("predictions.jsonl", "experiments.jsonl", "actual_results.jsonl", "state.json", "learning.md"):
        shutil.copy2(os.path.join(root, n), os.path.join(d, n))
    return d


def write_learning(root, g, win, f, v, results, verdict, rejected, revised):
    lines = [f"\n## 第{g}世代\n",
             f"- 採用案: {agents.action_text(f, v)}(担当{win})。変更条件は1つだけ。",
             f"- 仮想結果(基準=変更なし、利益差。すべて仮想): " +
             " / ".join(f"{r['scenario']['id']}:{r['delta_profit']:+,}円" for r in results),
             f"- 仮想判定: {verdict}。仮想なので成功としても未検証。",
             "- 不採用: " + " / ".join(f"{r['agent']}={r['reason']}" for r in rejected),
             "- 失敗・未確認: 実測なし。需要の弾力性は誰も実測していない。広告費の効果は不明。担当はLLMではなく規則ベース。",
             "- 規則8(予測誤差が小さい担当の考え方の共有): 実測が無いため未実施。仮想誤差は能力評価に使わない。",
             "- 能力値: 3人とも未評価(実測履歴なし)。",
             "- 次世代への継承: 上記の仮想結果は仮説として引き継ぐ。事実扱いしない。実測の取得方法の承認待ち。"]
    with open(os.path.join(root, "learning.md"), "a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
