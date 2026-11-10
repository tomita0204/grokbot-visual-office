# 変更履歴

本リポジトリは Grokbot Visual Office（Apache-2.0）のコミット `8ec800f639c1af4a6502d803a1dbb59d8c0066b6` を基点とする。原著作権とライセンスは `NOTICE`、`LICENSE` を参照。

## 案件1004

- `.gitignore`: 実行時データと一時検証ファイルを Git 管理対象外にした。
- `docs/reference/`: AIVirtualOffice の `docs/reference/01-spec.md`〜`06-ui-base-comparison.md` を参照資料として原文のまま複写した。これらは承認済み design v1 の正本ではない。
- `server/state.py`: 固定対応表、状態 JSON の一部検証、contentHash、原子的書き込みを追加した。状態契約の全項目の検証は未完了。
- `server/ledger.py`: 読み取り専用接続による台帳の列限定取得を追加した。収集部との接続は未実装。
- `tests/unit/`: 席の対応、ハッシュ、書き込み、台帳のフィクスチャによる基礎検証を追加した。
- `tests/evidence/`: 実施した基礎検証の記録を追加した。
