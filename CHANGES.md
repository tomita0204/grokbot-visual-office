# 変更履歴

本リポジトリは Grokbot Visual Office（Apache-2.0）のコミット `8ec800f639c1af4a6502d803a1dbb59d8c0066b6` を基点とする。原著作権とライセンスは `NOTICE`、`LICENSE` を参照する。

## 案件1004

- `.gitignore`: 実行時データと一時検証ファイルを Git 管理対象外にした。
- `docs/reference/`: AIVirtualOffice の `docs/reference/01-spec.md`〜`06-ui-base-comparison.md` を参照資料として原文のまま複写した。承認済み design v1 の正本ではない。
- `server/state.py`: 8体の固定対応表、状態 JSON v2 の検証、contentHash と原子的書き込みを追加した。
- `server/ledger.py`: `mode=ro` と `query_only` による列限定の台帳取得を追加した。実スキーマは小数秒付き。パースで秒精度と小数秒付きの両形式を許容し、状態 JSON への出力は秒精度に正規化する。不正形式は推測補正しない。
- `server/collector.py`、`server/upstream.py`: 上流 GET と台帳からの状態収集、障害時の前回値保持、利用枠、承認一覧、定期更新を追加した。利用枠の月間枠は API に `available` がないため、使用率または残率がある場合に利用可能と扱う。リセット時刻の小数秒も秒精度に正規化する。
- `server/http.py`、`server/main.py`、`server/config.py`、`config/office.json`: ループバック HTTP サーバー、限定されたチャット中継、CSRF・Origin・レート・サイズ・ID 検査、秘密を含まない設定を追加した。
- `index.html`、`styles.css`、`src/i18n.js`、`src/main.js`、`src/ui.js`: 日本語表示、パネル、鮮度、利用枠と1対1チャットを追加した。承認操作とルーム送信の UI は設けない。
- `src/engine.js`、`adapters/openmausbot.js`: 状態 v2 と既存エンジンの接続、カメラ、描画負荷の抑制、名札の日本語フォントを追加した。
- `README.md`、`docs/operations/office.md`: 起動・設定・運用例・ヘルスチェック・ロールバックの案内を追加した。
- `tests/unit/`、`tests/contract/`、`tests/integration/`、`tests/security/`、`tests/evidence/`: フィクスチャとモックによるテスト、読み取り専用 GET 契約確認と結果を追加した。

### 実装時の判断

- 送信・履歴のレート制限は接続元ソケット IP を使い、クライアントが偽装できる転送ヘッダを信用しない。リバースプロキシ経由の利用者は同じ枠を共有する。
- プラットフォーム取得失敗時、前回が承認待ち・完了・オフラインのボットは、状態 JSON の整合条件を守るため当該ボットの前回値を保持する。台帳側の全体承認一覧は更新する。
- 状態と主案件は担当案件の全件から判定し、表示用5件は停止・承認待ち・直近完了を優先度と更新順で選ぶ。Done は最大3件とする。

### QA 差し戻し対応

- `index.html`、`styles.css`、`src/main.js`、`src/engine.js`: カメラを上部バーの外に置き、全景プリセットと上部バーの実測高さに応じた描画領域を追加した。スマホ・横向きの上部バーとパネルの配置を調整した。
- `src/ui.js`、`styles.css`: 鮮度切れを橙色で示し、上部バーの同一内容の再描画を抑制した。チャットを既存パネルに移し、履歴を ID ごとの差分で更新してスクロール位置を保つ。
- `tests/unit/`、`tests/evidence/`: 差し戻し項目の構造検査と合成 DOM による履歴更新の回帰検査、検証記録を追加した。画面実測は含まない。

- `src/ui.js`、`tests/unit/test_chat_diff.js`: 定期取得では保持済みの最新履歴より新しいメッセージだけを追加し、新着がない場合の DOM とスクロール位置を維持するよう修正した。

- `styles.css`、`tests/unit/test_qa_regressions.py`: iPad・中間幅の上部バーをコンパクトにし、PC・iPad ではカメラプリセットを非表示にした。ボトムシートの条件は維持した。
