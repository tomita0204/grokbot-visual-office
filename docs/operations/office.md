# ローカル実行と運用例

本書は配置例です。ホストの設定を自動変更しません。`config/office.json` に秘密を記載しないでください。

## 実行

Python 3.12 の標準ライブラリだけを使います。作業ディレクトリをリポジトリのルートにして `python3 -m server.main --config config/office.json` を実行します。`listen.host` は `127.0.0.1` に固定し、`upstream.baseUrl` もループバックの HTTP のみを受け付けます。`/healthz` はプロセスの応答を確認します。収集の成功は `/state/agents.json` の `office.sources` と `office.updatedAt` で別に確認します。

初回に上流を取得できなければ状態ファイルは作成しません。取得失敗時は前回の値を保持し、取得元ごとの状態を表示します。`data/agents.json` は実データを含み得るため共有・コミットしません。収集は原則60秒、利用枠は15分ごとです。

`public.origin` は公開先オリジンを完全一致で設定します。空欄ではチャット送信が無効です。`public.appUrl` が空欄ではアプリへのリンクは表示しません。実際のホスト名・認証・TLS はリリース時に別途決定します。設定変更時は起動時の読み直しが必要です。

| 設定 | 意味 |
|---|---|
| `listen.host`, `listen.port` | ローカル待受とポート |
| `upstream.baseUrl`, `upstream.timeoutSec` | OpenMausBot のループバック URL とタイムアウト |
| `ledger.path`, `ledger.timeoutSec` | 台帳のパスと読取待ち時間。`mode=ro` と `query_only` |
| `state.path`, `state.refreshSec`, `state.staleAfterSec` | 状態出力先、収集間隔、古さの閾値 |
| `public.origin`, `public.basePath`, `public.appUrl`, `public.roomDeepLink` | オリジン、配置パス、アプリ URL、ルームリンク設定 |
| `display.agents`, `display.showLangSwitch` | 表示対象と言語切り替え。今回は8体・日本語固定 |
| `limits.chatMaxChars`, `chatPerMinute`, `historyPerMinute`, `bodyMaxBytes`, `maxConnections` | 送信文字数、送信・履歴レート、本文バイト数、同時接続の上限 |
| `timezone` | 表示・集計のタイムゾーン。今回は Asia/Tokyo |

初版の配置パスは `/`、ルームはアプリのルートへのリンクのみです。`basePath`・`roomDeepLink` を変更した動作は未対応です。ローカルの別プロセスは OpenMausBot に直接アクセスできるため、本サーバーはその権限を制限しません。

## systemd の例（インストールしない）

```ini
[Unit]
Description=Sakamichi Works Virtual Office
After=network.target

[Service]
Type=simple
User=REPLACE_USER
WorkingDirectory=/path/to/SakamichiWorks-VirtualOffice
ExecStart=/usr/bin/python3 -m server.main --config config/office.json
Restart=on-failure
NoNewPrivileges=true

[Install]
WantedBy=default.target
```

## リバースプロキシの例（設定しない）

```nginx
location = /healthz { return 404; }
location / {
    proxy_pass http://127.0.0.1:8804;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

認証と TLS はリリースで決める Cloudflare Access とリバースプロキシの責務です。例をそのまま公開してはいけません。

## 確認とロールバック

1. ローカルから `curl -fsS http://127.0.0.1:8804/healthz` で応答を確認します。
2. 状態を確認する場合は実データを端末ログや公開場所に残さず、`office.updatedAt` と `office.sources` の成否を確認します。
3. ロールバックする場合は、別途許可された運用者が停止・配置変更を行い、以前の確認済みコミットへ戻してからヘルスと状態鮮度を再確認します。データベースを書き換えません。本作業はホストの停止・再起動や配置変更を実行しません。

停止・承認待ち・直近完了の優先状態を決める案件が更新順の上位5件から外れ、状態と案件一覧の契約を同時に満たせない場合、状態ファイルの更新を止め `schema_invalid:priority_case_outside_limit` をログに出します。前回ファイルは残り、画面の鮮度が古くなります。プラットフォーム取得失敗時に前回が承認待ち・完了・オフラインだったボットは、そのボットの前回値を保持します。全体承認一覧は台帳から更新します。

レート制限の利用者識別は接続元ソケット IP を用い、転送ヘッダを信用しません。そのため、リバースプロキシ経由では利用者間でレート枠を共有します。実運用で利用者別の制御が必要なら、信頼するプロキシ境界をリリース時に別途設計してください。
