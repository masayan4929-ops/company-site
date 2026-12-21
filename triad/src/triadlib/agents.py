"""3人の担当。各自が自分の前提だけで予測・提案・反論・修正を行う(規則ベースの実装)。
注意: これはプログラムで表現した担当であり、独立したLLMサブエージェントではない。"""
from . import model

CANNOT = "予測できない"

AGENTS = {
    "A": {"name": "販売戦略責任者", "elasticity": -2.0, "factor": "price", "value": 16000,
          "why": "値下げで購入のきっかけを増やし、販売数を伸ばす"},
    "B": {"name": "顧客価値責任者", "elasticity": -1.2, "factor": "price", "value": 19000,
          "why": "価値を理解する顧客は価格に鈍いので、少し値上げしても離れにくい"},
    "C": {"name": "利益分析責任者", "elasticity": None, "factor": "ad", "value": 5000,
          "why": "広告費を半分にすれば、販売数が同じなら利益が5,000円増える(広告の効果は実測がなく不明)"},
}
LABEL = {"price": "販売価格", "ad": "広告費", "customers": "対象顧客数"}


def action_text(factor, value):
    return f"{LABEL[factor]}を{model.BASELINE[factor]:,}円→{value:,}円" if factor != "customers" else f"対象顧客数を{model.BASELINE[factor]}人→{value}人"


def predict(agent_id, factor, value):
    """自分の前提(弾力性)だけで予測する。根拠がなければ『予測できない』。"""
    a = AGENTS[agent_id]
    params = model.with_change(factor, value)
    if a["elasticity"] is None:
        return CANNOT  # 利益担当は需要の実測がないため、販売数を伴う予測は出さない
    r = model.evaluate(params, a["elasticity"])
    return {"sold": r["sold"], "profit": r["profit"], "label": "仮想"}


def prediction_record(generation, agent_id, factor, value, kind="prediction", note=""):
    a = AGENTS[agent_id]
    pred = predict(agent_id, factor, value)
    act = action_text(factor, value)
    why = a["why"]
    if kind == "adopted_prediction":
        why = "需要の実測がなく数値を出せない" if pred == CANNOT else f"自分の前提(価格弾力性{a['elasticity']})で計算"
    if pred == CANNOT:
        line = f"{act} → 販売数・利益とも{CANNOT} → {why}"
    else:
        line = f"{act} → 販売{pred['sold']}個・利益{pred['profit']:,}円(いずれも仮想) → {why}"
    return {"kind": kind, "generation": generation, "agent": agent_id, "agent_name": a["name"],
            "factor": factor, "value": value, "action": act, "predicted": pred, "line": line,
            "basis": "仮想モデル(弾力性は担当の仮定)", "virtual": True, "note": note}


def worst_delta(factor, value):
    """4シナリオで『同じシナリオの基準(変更なし)』と比べた利益差の最悪値。数値化できなければNone。"""
    p = model.with_change(factor, value)
    worst = None
    for s in model.SCENARIOS:
        try:
            cand = model.evaluate(p, s["elasticity"], s["shift"])["profit"]
        except model.CannotPredict:
            return None
        base = model.evaluate(model.BASELINE, s["elasticity"], s["shift"])["profit"]
        d = cand - base
        if worst is None or d < worst[0]:
            worst = (d, s["id"])
    return worst


def rebuttal(me, other, factor, value):
    """相手の案への反論。数値の根拠はモデルから計算する。"""
    w = worst_delta(factor, value)
    act = action_text(factor, value)
    if w is None:
        claim = f"{act}は販売数を数値で予測できず、他案と比べられない。"
        ev = {"worst_delta": None}
    else:
        claim = f"{act}は最悪の仮想シナリオ{w[1]}で、変更なしより利益が{w[0]:+,}円(仮想)になる。"
        ev = {"worst_delta": w[0], "scenario": w[1], "label": "仮想"}
    return {"kind": "rebuttal", "generation": None, "from": me, "target": other, "claim": claim,
            "evidence": ev, "virtual": True}


def revise(agent_id, factor, value):
    """最悪ケースの悪化が基準利益の10%超なら、変更幅を半分にして出し直す。それ以外は据え置き。"""
    w = worst_delta(factor, value)
    if w is None or factor != "price":
        return factor, value, "数値化できないため修正なし"
    if w[0] < -0.10 * model.GEN5_VIRTUAL["profit"]:
        base = model.BASELINE[factor]
        new = int(round((base + (value - base) / 2) / 500.0) * 500)
        return factor, new, f"最悪シナリオ{w[1]}で{w[0]:+,}円(仮想)と大きいため変更幅を半分に修正"
    return factor, value, "最悪ケースが許容内のため修正なし"
