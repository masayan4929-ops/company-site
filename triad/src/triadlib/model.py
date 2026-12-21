"""仮想需要モデル。すべて【仮想】の仮定であり、実績や実証済みの需要モデルではない。

仮定:
  売れる数 = 基準販売数14 × 需要規模 × (価格/18000)^弾力性 × (顧客数/160)
  基準点(18,000円で14個)は第5世代の仮想記録を借りたもの。実測ではない。
  広告費の効果はモデルに無い → 広告費を変える案の販売数は「予測できない」。
"""
BASELINE = {"price": 18000, "cost": 5000, "customers": 160, "ad": 10000}
BASE_SOLD = 14  # 仮想(第5世代の仮想記録)
GEN5_VIRTUAL = {"price": 18000, "customers": 160, "sold": 14, "ad": 10000, "profit": 172000, "virtual": True}

SCENARIOS = [
    {"id": "S1", "name": "低感度(仮想)", "elasticity": -0.8, "shift": 1.0},
    {"id": "S2", "name": "中感度(仮想)", "elasticity": -1.5, "shift": 1.0},
    {"id": "S3", "name": "高感度(仮想)", "elasticity": -2.5, "shift": 1.0},
    {"id": "S4", "name": "需要全体-20%(仮想)", "elasticity": -1.5, "shift": 0.8},
]


class CannotPredict(Exception):
    """モデルに根拠がなく、数値を出せない。"""


def profit(params, sold):
    return (params["price"] - params["cost"]) * sold - params["ad"]


def sold(params, elasticity, shift=1.0):
    if params["ad"] != BASELINE["ad"]:
        raise CannotPredict("広告費の効果を示す根拠(実測)がない")
    q = BASE_SOLD * shift * (params["price"] / BASELINE["price"]) ** elasticity * (params["customers"] / BASELINE["customers"])
    return min(round(q), params["customers"])


def evaluate(params, elasticity, shift=1.0):
    s = sold(params, elasticity, shift)
    return {"sold": s, "profit": profit(params, s)}


def with_change(factor, value):
    p = dict(BASELINE)
    p[factor] = value
    return p
