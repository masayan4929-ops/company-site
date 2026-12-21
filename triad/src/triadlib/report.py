"""毎日の必須報告4項目と、ChatGPT向けの簡潔な管理報告を作る。"""
import json
import os
from . import ledger

H = ["① 今日の3人の予測", "② 昨日の予測と実績の差", "③ 採用案と成功条件・撤退条件", "④ 失敗や未確認の点"]


def daily(root, g):
    P = ledger.read(os.path.join(root, "predictions.jsonl"))
    E = ledger.read(os.path.join(root, "experiments.jsonl"))
    A = [a for a in ledger.read(os.path.join(root, "actual_results.jsonl")) if a.get("virtual") is False]
    gp = [p for p in P if p["generation"] == g]
    dec = next(p for p in gp if p["kind"] == "decision")
    exp = next(e for e in E if e["generation"] == g and e["kind"] == "virtual_experiment")
    L = [f"# 第{g}世代 毎日の報告(すべて仮想の試験運転)\n", f"## {H[0]}"]
    for p in gp:
        if p["kind"] in ("prediction", "revision", "adopted_prediction"):
            tag = {"prediction": "当初", "revision": "修正後", "adopted_prediction": "採用案へ"}[p["kind"]]
            L.append(f"- 担当{p['agent']}({tag}): {p['line']}")
    L.append("- 実店舗の結果予測: 3人とも「予測できない」(実店舗データ未接続)")
    L.append(f"\n## {H[1]}")
    if not A:
        L.append("- 実測データがありません。前日(第%d世代)の予測と実績の差は計算できず、すべて【未検証】です。" % (g - 1))
    else:
        L.append(f"- 実測 {len(A)} 件あり。能力値の計算に使用。")
    de = next((e for e in E if e["generation"] == g and e["kind"] == "virtual_diff"), None)
    if de:
        L.append("- 参考(仮想どうしの差・能力評価には使わない): " + json.dumps(de["diffs"], ensure_ascii=False))
    L.append(f"\n## {H[2]}")
    L += [f"- 採用案(1つだけ): {dec['action']}(担当{dec['adopted_agent']})", f"- {dec['success']['line']}", f"- {dec['withdraw']['line']}",
          f"- 仮想実験の判定: {exp['verdict']}(仮想)"]
    L.append(f"\n## {H[3]}")
    L += ["- 実測データなし。すべての数字は仮想で、需要モデルは仮定。", "- 広告費の効果はモデル化できない(予測できない)。",
          "- 3人は規則で動くプログラムで、独立したLLMサブエージェントではない。", "- 能力値は3人とも未評価。"]
    path = os.path.join(root, "reports", f"gen{g:03d}_daily.md")
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")
    return path


def admin(root, g, verify_result, extra):
    tr = {}
    tp = os.path.join(root, "tests", "last_result.json")
    if os.path.exists(tp):
        tr = json.load(open(tp, encoding="utf-8"))
    E = ledger.read(os.path.join(root, "experiments.jsonl"))
    exp = next(e for e in E if e["generation"] == g and e["kind"] == "virtual_experiment")
    viol = verify_result["violations"]
    L = [f"# ChatGPT向け管理報告(第{g}世代)\n",
         f"- 現在の世代: 第{g}世代まで完了(仮想試験運転)。次は第{g+1}世代",
         f"- 実施内容: 3人が予測→反論→修正→1案採用→仮想実験(4シナリオ)。採用案: {exp['changed_factor']}のみ変更",
         f"- 検証結果: 自動検証 合格{len(verify_result['passed'])}項目 / 違反{len(viol)}件",
         f"- 仮想実験の判定: {exp['verdict']}(仮想。実測ではない)",
         "- 発見した問題: " + (extra.get("problems") or "なし"),
         "- 改善内容: " + (extra.get("fixes") or "なし"),
         f"- テスト: 成功{tr.get('passed','未実施')} / 失敗{tr.get('failed','未実施')}",
         "- 証拠ファイル: triad/predictions.jsonl, experiments.jsonl, verification.md, learning.md, reports/gen%03d_daily.md, tests/last_result.json" % g,
         "- 未解決事項: 実測ゼロ。能力値は未評価。広告費の効果は予測できない。担当は規則ベースでLLMではない",
         "- ChatGPTに求める判断: (1)実店舗データを接続してよいか(接続方法・範囲) (2)定期運転の方式(構築・検証報告書 §6 の案から) (3)担当を本物のLLMサブエージェントにするか",
         "- 次世代への提案: 小さな実測を1つ取る(承認後)。承認が出るまでは同じ条件の仮想実験を増やさない"]
    path = os.path.join(root, "reports", f"gen{g:03d}_chatgpt.md")
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")
    return path
