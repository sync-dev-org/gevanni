# gevanni

gevanni は、画像と動画などの生成 API を YAML の job から呼び、生成物を file に保存する CLI `gev` である。provider の API ごとに subcommand を持ち、最初の subcommand は Gemini API を呼ぶ `gev gemini` である。

`gev gemini` は認証情報を環境変数 `GEMINI_API_KEY` から読み、接続先を環境変数 `GOOGLE_GEMINI_BASE_URL` で差し替えられる。

Python 3.12 以上と uv を使う。

```bash
uv sync
uv run gev gemini validate -c job.yaml
uv run gev gemini run -c job.yaml
uv run gev gemini fetch -c job.yaml --request-id <interaction-id>
uv run gev gemini cancel --request-id <interaction-id>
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
`version` は省略時 1。`seed` を指定すると `generation_config.seed` に渡す。
動画は `background: true`、`store: true` で要求する。

`run` は生成から保存までを行い、`fetch` は指定した interaction を一回取得する。
未完了の `fetch` は file を作らず `status: in_progress` を返す。
`fetch` は model の登録と保存先の欄を検証し、生成時の入力 file が移動・削除されても取得できる。
`cancel` は interaction ID だけで呼べる。`-c` は省略可能で、job の存在や内容に依存しない。
`validate` は API や認証情報を使わずに job と model の値を検証する。
`run` と `fetch` は model が出力した media だけを保存し、stdout に block style の YAML を返す。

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
CLI は job を書き換えず、interaction の state を保存しない。呼び出す側が `request_id` を保存する。
`run` の受付後に状態の取得や保存が失敗した場合も、stdout の YAML に `request_id`、
最後に確認できた API の `status`、空の `takes` を返す。終了 code 1 と stderr が処理の失敗を示す。
保存に失敗した時は API の `status` が `completed` の場合もあるため、呼び出す側は終了 code も確認する。
検証や通信のエラーは終了 code 1、生成の `failed` や `cancelled` などは終了 code 2 で返す。
`cancel` は API が返した状態を報告し、取り消しが完了した場合は終了 code 0 で返す。

認証情報は環境変数 `GEMINI_API_KEY` から読む。接続先は `GOOGLE_GEMINI_BASE_URL` で
差し替えられ、省略時は `https://generativelanguage.googleapis.com` を使う。
gevanni は認証情報を file や keychain に保存しない。
API キーは、秘密値の管理の仕組みから `gev` の process の環境変数にだけ渡す。

開発用の検査:

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```

test の並列数は host の構成と共有資源の割当に合わせて `pytest -n` に渡す。
