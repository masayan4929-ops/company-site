# TRIAD 基本運用規則
- このディレクトリ(triad/)は独立。サイト本体(../index.html 等)には触れない。
- ルールは rules.md が正。変更しない。
- 台帳(predictions / experiments / actual_results .jsonl)は追記のみ。過去行を編集・削除しない。
- 仮想データは experiments.jsonl、実測は actual_results.jsonl(承認者と出所が必須)。混ぜない。
- 実行: `python3 src/run.py run-generation N` → `python3 src/run.py verify` → `python3 tests/run_tests.py`
- 実店舗操作・支出・外部公開・定期運転の開始は、人の承認が出るまで行わない。
- 報告では「実装した」ではなく、実行結果と確認できなかった点を書く。
