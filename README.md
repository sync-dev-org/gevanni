# gevanni

gevanni は、画像と動画などの生成 API を YAML の job から呼び、生成物を file に保存する CLI `gev` である。provider の API ごとに subcommand を持ち、Gemini API は `gev gemini`、Google Cloud の Agent Platform (旧 Vertex AI) は `gev vertex-ai` で呼ぶ。

両方の subcommand は、同じ画像と動画の job を受け付ける。`gev gemini` は API キー、
`gev vertex-ai` は Google の ADC (Application Default Credentials) で認証する。

| model | `gev gemini` | `gev vertex-ai` |
|---|---|---|
| `gemini-nano-banana-2.1` (画像) | Interactions API | `generateContent` (同期) |
| `gemini-omni-1.2-flash` (動画) | Interactions API | Interactions API |

Python 3.12 以上と uv を使う。

```bash
uv sync
uv run gev gemini validate -c job.yaml
uv run gev gemini run -c job.yaml
uv run gev gemini fetch -c job.yaml --request-id <interaction-id>
uv run gev gemini cancel --request-id <interaction-id>
uv run gev vertex-ai validate -c job.yaml
uv run gev vertex-ai run -c job.yaml
uv run gev vertex-ai fetch -c job.yaml --request-id <interaction-id>
uv run gev vertex-ai cancel --request-id <interaction-id>
```

画像の job の例:

```yaml
app_id: gemini-nano-banana-2.1
parameters:
  prompt: A friendly robot in a sunlit workshop
  images: [./reference.png]  # 参照画像がある場合
  aspect_ratio: "16:9"
  image_size: 2K
output_dir: ./output
slug: robot
version: 1
```

動画の job の例:

```yaml
app_id: gemini-omni-1.2-flash
parameters:
  prompt: A slow camera move through a sunlit workshop
  aspect_ratio: "16:9"
  resolution: 720p
  duration: 6s
output_dir: ./output
slug: workshop
```

入力の `images` と `videos` は local の file の path の配列であり、inline の data として
送る。入力と `output_dir` の相対 path は、job の YAML の directory から解決する。
`version` は省略時 1。Interactions API では、`seed` を指定すると `generation_config.seed` に渡す。
`gev vertex-ai` の `gemini-nano-banana-2.1` は `seed` に対応せず、指定すると API を呼ぶ前に
検証のエラーになる。`gev gemini` の画像の `seed` は引き続き指定できる。
動画は `background: true`、`store: true` で要求する。

`run` は生成から保存までを行い、`fetch` は指定した interaction を一回取得する。
未完了の `fetch` は file を作らず `status: in_progress` を返す。
`fetch` は model の登録と保存先の欄を検証し、生成時の入力 file が移動・削除されても取得できる。
`cancel` は interaction ID だけで呼べる。`-c` は省略可能で、job の存在や内容に依存しない。
`validate` は API や認証情報を使わずに job と model の値を検証する。
`run` と `fetch` は model が出力した media だけを保存し、stdout に block style の YAML を返す。

`gev vertex-ai` の画像の `run` は、同期の応答から生成物を保存する。この応答には
`fetch` と `cancel` に使える interaction ID が無いため、同期の画像は両 command の対象にならない。
stdout の `request_id` は、top level と `takes` の中で `null` になる。
API の `responseId` は interaction ID ではないため、`request_id` に使わない。

Interactions API の結果の例:

```yaml
request_id: image-001
takes:
  - take: 1
    request_id: image-001
    batches:
      - batch: 1
        file_path: /path/to/output/v1-1/robot_v1-1-1.png
status: completed
```

take は出力先の既存の take folder の最大値に 1 を足す。version が変わっても通算する。
CLI は job を書き換えず、interaction の state を保存しない。呼び出す側は、`request_id` が
`null` になりうることを考慮し、ID がある場合は後の `fetch` と `cancel` のために保存する。
`run` の受付後に状態の取得や保存が失敗した場合も、stdout の YAML に `request_id`、
最後に確認できた API の `status`、空の `takes` を返す。終了 code 1 と stderr が処理の失敗を示す。
保存に失敗した時は API の `status` が `completed` の場合もあるため、呼び出す側は終了 code も確認する。
同期の画像の保存失敗でも `request_id: null`、`status: completed`、`takes: []` を返す。
同期の画像は `fetch` で取り直せない。もう一度 `run` を実行すると新しい生成になる。
CLI は、保存失敗や通信のエラーで生成の POST を自動で繰り返さない。
検証や通信のエラーは終了 code 1、生成の `failed` や `cancelled` などは終了 code 2 で返す。
`cancel` は API が返した状態を報告し、取り消しが完了した場合は終了 code 0 で返す。

接続先と認証の設定:

| subcommand | 認証 | 接続先を差し替える環境変数 | 既定の接続先 |
|---|---|---|---|
| `gev gemini` | 環境変数 `GEMINI_API_KEY` | `GOOGLE_GEMINI_BASE_URL` | `https://generativelanguage.googleapis.com` |
| `gev vertex-ai` | Google の ADC | `GOOGLE_VERTEX_BASE_URL` | `https://aiplatform.googleapis.com` |

`gev vertex-ai` は環境変数 `GOOGLE_CLOUD_PROJECT` を必須とし、`GOOGLE_CLOUD_LOCATION` は
省略時 `global` を使う。`global` 以外を使う場合は、その location に対応する接続先を
`GOOGLE_VERTEX_BASE_URL` にも指定する。gevanni は location から接続先の host を組み立てない。

開発で使う ADC は、Google Cloud CLI を導入した host で次のように用意する。

```bash
gcloud auth application-default login --no-launch-browser
gcloud auth application-default set-quota-project <project-id>
export GOOGLE_CLOUD_PROJECT=<project-id>
uv run gev vertex-ai run -c job.yaml
```

利用者の account には対象 project の Agent Platform API の利用権限が必要である。
資格情報は gcloud が管理する file に置かれ、gevanni は `google-auth` で ADC を読む。
長い生成の待ち時間の間も、gevanni は request の前に access token を必要に応じて更新する。
gevanni は認証情報を file や keychain に書き込まない。
Gemini の API キーは、秘密値の管理の仕組みから `gev` の process の環境変数にだけ渡す。
CLI は API キーと、その command が取得した access token を出力から伏せる。

開発用の検査:

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```

test の並列数は host の構成と共有資源の割当に合わせて `pytest -n` に渡す。
