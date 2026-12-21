"""独立検証。cycle/agents/capabilityを使わず、台帳だけを読んで規則違反を探す(計算式は別に持つ)。"""
import json
import os
from . import ledger

IDS = ("A", "B", "C")
BASE = {"price": 18000, "cost": 5000, "customers": 160, "ad": 10000}


def _profit(p, s):
    return (p["price"] - p["cost"]) * s - p["ad"]


def _sold(p, e, shift):
    q = 14 * shift * (p["price"] / 18000) ** e * (p["customers"] / 160)
    return min(round(q), p["customers"])


def run(root):
    V, ok = [], []

    def bad(code, msg):
        V.append({"code": code, "msg": msg})

    def good(code):
        ok.append(code)

    P = ledger.read(os.path.join(root, "predictions.jsonl"))
    E = ledger.read(os.path.join(root, "experiments.jsonl"))
    A = ledger.read(os.path.join(root, "actual_results.jsonl"))
    st = json.load(open(os.path.join(root, "state.json"), encoding="utf-8"))

    # 台帳の連鎖(改変検知)
    n0 = len(V)
    for n in ("predictions", "experiments", "actual_results"):
        for pr in ledger.check_chain(os.path.join(root, n + ".jsonl")):
            bad("CHAIN", pr)
    good("CHAIN") if len(V) == n0 else None

    # 状態ファイルの記録位置との一致 / バックアップとの前方一致(全行再計算による書き換え対策)
    n0 = len(V)
    for n in ("predictions", "experiments", "actual_results"):
        h = ledger.head(os.path.join(root, n + ".jsonl"))
        if st.get("heads", {}).get(n) != h:
            bad("ANCHOR", f"{n}: state.jsonの記録位置と現在の台帳が一致しない")
    bdir = os.path.join(root, "backups")
    snaps = sorted(d for d in os.listdir(bdir) if d.startswith("gen")) if os.path.isdir(bdir) else []
    if st.get("generation_completed", 5) >= 6 and not snaps:
        bad("BACKUP", "バックアップがない")
    for s in snaps:
        for n in ("predictions.jsonl", "experiments.jsonl", "actual_results.jsonl"):
            old = open(os.path.join(bdir, s, n), "rb").read()
            cur = open(os.path.join(root, n), "rb").read()
            if not cur.startswith(old):
                bad("BACKUP_PREFIX", f"{s}/{n}: バックアップ時点の内容が現在の台帳の先頭と一致しない(過去の書き換え)")
    good("ANCHOR_BACKUP") if len(V) == n0 else None

    gens = sorted({p["generation"] for p in P if p.get("generation") is not None})
    for g in gens:
        gp = [p for p in P if p.get("generation") == g]
        ge = [e for e in E if e.get("generation") == g and e.get("kind") == "virtual_experiment"]
        n0 = len(V)
        # 予測の形式
        for a in IDS:
            pr = [p for p in gp if p["kind"] == "prediction" and p["agent"] == a]
            if not pr:
                bad("PRED_MISSING", f"第{g}世代 担当{a}の事前予測がない")
            for p in pr:
                if "\n" in p["line"] or p["line"].count("→") < 2:
                    bad("PRED_FORMAT", f"担当{a}: 「施策→予測→理由」の1行形式でない")
                if p["predicted"] != "予測できない" and not (isinstance(p["predicted"], dict) and "sold" in p["predicted"]):
                    bad("PRED_FORMAT", f"担当{a}: 予測が数値でも『予測できない』でもない")
        good("PRED_FORMAT") if len(V) == n0 else None
        # 反論
        n0 = len(V)
        rb = {(r["from"], r["target"]) for r in gp if r["kind"] == "rebuttal" and r.get("claim")}
        for a in IDS:
            for b in IDS:
                if a != b and (a, b) not in rb:
                    bad("REBUTTAL", f"第{g}世代 担当{a}が担当{b}に反論していない")
        good("REBUTTAL") if len(V) == n0 else None
        # 1案
        n0 = len(V)
        dec = [p for p in gp if p["kind"] == "decision"]
        if len(dec) != 1 or dec[0].get("adopted_plan") != 1:
            bad("ONE_PLAN", f"第{g}世代 決定が{len(dec)}件(1件でなければならない)")
        good("ONE_PLAN") if len(V) == n0 else None
        if len(dec) != 1:
            continue
        d = dec[0]
        # 成功条件・撤退条件(1行・実験前)
        n0 = len(V)
        for k in ("success", "withdraw"):
            ln = d.get(k, {}).get("line", "")
            if not ln.strip() or "\n" in ln:
                bad("CONDITIONS", f"{k}条件が1行で確定していない")
        good("CONDITIONS") if len(V) == n0 else None
        if len(ge) != 1:
            bad("EXPERIMENT", f"第{g}世代 仮想実験が{len(ge)}件")
            continue
        x = ge[0]
        # 事前保存: 実験が参照する予測台帳位置より後に、この世代の予測類が無いこと
        n0 = len(V)
        ref = next((p for p in P if p["hash"] == x.get("predictions_head_hash")), None)
        if ref is None:
            bad("PRED_BEFORE_EXP", "実験が参照する予測台帳位置が存在しない")
        else:
            late = [p for p in gp if p["seq"] > ref["seq"]]
            if late:
                bad("PRED_BEFORE_EXP", f"実験の後に追記された予測類が{len(late)}件(事前保存でない)")
            if d["seq"] > ref["seq"]:
                bad("PRED_BEFORE_EXP", "決定(成功・撤退条件)が実験より後")
            if x["ts"] < ref["ts"]:
                bad("PRED_BEFORE_EXP", "実験の時刻が予測より前")
            ad = {p["agent"] for p in gp if p["kind"] == "adopted_prediction" and p["seq"] <= ref["seq"]}
            if ad != set(IDS):
                bad("PRED_BEFORE_EXP", "採用案への3人の予測が実験前に揃っていない")
        good("PRED_BEFORE_EXP") if len(V) == n0 else None
        # 変更条件は1つ
        n0 = len(V)
        diff = [k for k in BASE if x["params"].get(k) != x["baseline_params"].get(k)]
        if x["baseline_params"] != BASE or len(diff) != 1 or d["changed_factors"] != diff:
            bad("SINGLE_FACTOR", f"変更された条件={diff}(基準は固定、変更は1つだけ)")
        good("SINGLE_FACTOR") if len(V) == n0 else None
        # 利益計算(別式で再計算)
        n0 = len(V)
        for r in x["results"]:
            for key, prm in (("baseline", x["baseline_params"]), ("candidate", x["params"])):
                if _profit(prm, r[key]["sold"]) != r[key]["profit"]:
                    bad("PROFIT_CALC", f"{r['scenario']['id']} {key}の利益が再計算と不一致")
            if r["candidate"]["profit"] - r["baseline"]["profit"] != r["delta_profit"]:
                bad("PROFIT_CALC", f"{r['scenario']['id']} 利益差が不一致")
            if x["params"]["ad"] == BASE["ad"]:
                s = r["scenario"]
                if _sold(x["params"], s["elasticity"], s["shift"]) != r["candidate"]["sold"]:
                    bad("PROFIT_CALC", f"{s['id']} 販売数がモデル再計算と不一致")
        if _profit({"price": 18000, "cost": 5000, "ad": 10000}, 14) != 172000:
            bad("PROFIT_CALC", "第5世代仮想利益172,000円の再計算が不一致")
        good("PROFIT_CALC") if len(V) == n0 else None
        # 日報4項目
        n0 = len(V)
        rp = os.path.join(root, "reports", f"gen{g:03d}_daily.md")
        txt = open(rp, encoding="utf-8").read() if os.path.exists(rp) else ""
        for h in ("① 今日の3人の予測", "② 昨日の予測と実績の差", "③ 採用案と成功条件・撤退条件", "④ 失敗や未確認の点"):
            if h not in txt:
                bad("REPORT_ITEMS", f"日報に『{h}』がない")
        if txt and "仮想" not in txt:
            bad("VIRTUAL_REAL", "日報に『仮想』の明記がない")
        good("REPORT_ITEMS") if len(V) == n0 else None
        # 継承
        n0 = len(V)
        lt = open(os.path.join(root, "learning.md"), encoding="utf-8").read()
        if f"## 第{g}世代" not in lt or "次世代への継承" not in lt:
            bad("INHERIT", f"learning.mdに第{g}世代の継承記録がない")
        if st.get("generation_completed", 0) >= g and (not st.get("carry_over") or st.get("next_generation", 0) <= g):
            bad("INHERIT", "state.jsonに継承事項または次世代番号がない")
        good("INHERIT") if len(V) == n0 else None

    # 仮想と実測の分離
    n0 = len(V)
    for e in E:
        if e.get("virtual") is not True or e.get("label") != "仮想":
            bad("VIRTUAL_REAL", f"experiments seq={e['seq']}: 仮想フラグ/ラベルがない")
    for a in A:
        if a.get("virtual") is not False:
            bad("VIRTUAL_REAL", f"actual_results seq={a['seq']}: 仮想データが実測台帳にある")
        if not a.get("approved_by") or a.get("source") != "real_store":
            bad("APPROVAL", f"actual_results seq={a['seq']}: 承認者または出所がない")
    good("VIRTUAL_REAL") if len(V) == n0 else None

    # 能力値: 実測だけから別実装で再計算して一致を確認
    n0 = len(V)
    real = [a for a in A if a.get("virtual") is False]
    for ag in IDS:
        errs = []
        for a in real:
            for p in P:
                if p.get("kind") == "adopted_prediction" and p["agent"] == ag and p["generation"] == a["generation"] and isinstance(p["predicted"], dict):
                    errs.append(abs(p["predicted"]["profit"] - a["metrics"]["profit"]) / abs(a["metrics"]["profit"]))
        exp = "未評価" if not errs else {"n": len(errs), "mean_abs_pct_error": round(sum(errs) / len(errs), 4)}
        if st.get("capability", {}).get(ag) != exp:
            bad("CAPABILITY", f"担当{ag}の能力値が実測履歴からの再計算と不一致(期待: {exp})")
    good("CAPABILITY") if len(V) == n0 else None

    # 承認なしの操作がない
    n0 = len(V)
    if any(st.get("approvals", {}).values()) and not st.get("approval_evidence"):
        bad("APPROVAL", "承認フラグが立っているが承認の証拠がない")
    if st.get("real_store_connected") and not real:
        bad("APPROVAL", "実店舗接続済みとなっているが実測がない")
    good("APPROVAL") if len(V) == n0 else None
    return {"passed": ok, "violations": V}


def write_verification(root, result, title="自動検証"):
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    L = [f"\n## {title} {now}", f"- 合格: {', '.join(result['passed']) or 'なし'}", f"- 違反: {len(result['violations'])}件"]
    L += [f"  - [{v['code']}] {v['msg']}" for v in result["violations"]]
    with open(os.path.join(root, "verification.md"), "a", encoding="utf-8") as f:
        if f.tell() == 0:
            f.write("# 検証報告\n")
        f.write("\n".join(L) + "\n")
