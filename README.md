# gevanni

gevanni は、画像と動画などの生成 API を Python と JSON の job から呼ぶライブラリと、
生成物を保管庫に保存する REST の API、CLI `gev`、WebUI を持つ。provider の API ごとに subcommand を持ち、
Gemini API は `gev gemini`、Google Cloud の Agent Platform (旧 Vertex AI) は `gev vertex-ai`、
Topaz Labs の画像と動画の加工 API は `gev topaz`、fal.ai は `gev fal`、
LiteLLM の proxy は `gev litellm` で呼ぶ。

Google の二つの subcommand は、共通の構造を持つ画像・動画・音声・音楽の job を受け付ける。`gev gemini` は API キー、
`gev vertex-ai` は Google の ADC (Application Default Credentials) で認証する。
音声は Gemini の TTS、音楽は Lyria を使う。`gev gemini` は全 model を Interactions API で呼び、
画像・TTS・音楽は streaming を使わずに応答を受け取る。

| model | `gev gemini` | `gev vertex-ai` |
|---|---|---|
| `gemini-nano-banana-2.1` (画像) | Interactions API | `generateContent` (同期) |
| `gemini-omni-1.2-flash` (動画) | Interactions API | Interactions API |
| `gemini-3-pro-image` (画像) | Interactions API | `generateContent` (同期) |
| `gemini-3.1-flash-image` (画像) | Interactions API | `generateContent` (同期) |
| `gemini-3.1-flash-lite-image` (画像) | Interactions API | `generateContent` (同期) |
| `gemini-2.5-flash-image` (画像) | Interactions API | `generateContent` (同期) |
| `gemini-3.8-flash-tts` (音声) | Interactions API | `generateContent` (同期) |
| `gemini-3.8-flash-lite-tts` (音声) | Interactions API | `generateContent` (同期) |
| `lyria-002` (音楽) | — | `predict` (同期) |
| `lyria-3-pro-preview` (音楽) | Interactions API | Interactions API (streaming、保存は完了後) |
| `lyria-3-clip-preview` (音楽) | Interactions API | Interactions API (streaming、保存は完了後) |
| `lyria-3.5` (音楽) | Interactions API | — |

Python 3.12 以上を使う。

## インストール

### PyPI から入れる

WebUI と REST の API を使う場合は、`server` extra を指定して入れる。
pip を使う場合は、利用する Python の環境で次を実行する。

```bash
pip install 'gevanni[server]'
```

CLI を独立した環境に入れる場合は、uv の tool として入れる。

```bash
uv tool install 'gevanni[server]'
uv tool update-shell
```

PATH を更新した後は、新しい terminal で `gev` を使える。
Python から import する場合は、Python のコードを実行する環境に pip などで入れる。
画像の補助操作や Topaz の動画の情報の読み取りも使う場合は、
上の package 名を `gevanni[server,media]` に替える。
Python のライブラリと、別の service に接続する CLI だけを使う場合は、extra を省いて `gevanni` を入れられる。
PyPI では wheel を配布する。

### GitHub Release の wheel から入れる

[GitHub Releases](https://github.com/sync-dev-org/gevanni/releases) から、使う version の
`gevanni-X.Y.Z-py3-none-any.whl` を download する。`X.Y.Z` を download した version に置き換え、
その file のある directory で、次のいずれかを実行する。

```bash
pip install './gevanni-X.Y.Z-py3-none-any.whl[server]'
```

```bash
uv tool install './gevanni-X.Y.Z-py3-none-any.whl[server]'
uv tool update-shell
```

`media` extra も使う場合は、`[server]` を `[server,media]` に替える。
wheel から入れる場合も、依存する package の取得にはネットワーク接続が必要である。

### Windows のインストーラーから入れる

Windows では、[uv](https://docs.astral.sh/uv/getting-started/installation/) と
[Git for Windows](https://git-scm.com/downloads/win) を用意し、両方を PATH から使える状態にする。
[GitHub Releases](https://github.com/sync-dev-org/gevanni/releases) から
使う version の `gevanni-X.Y.Z-setup.exe` を download して実行する。
インストーラーは、uv で同じ version の `gevanni[server,media]` と依存する package を入れる。
Python の runtime と依存する package はインストーラーに同梱しないため、
インストール時には GitHub と依存する package の取得先へのネットワーク接続が必要である。
インストーラーには Authenticode の署名を付けていない。

インストール後は、新しい terminal で `gev` を使える。
Start menu の「gevanni」を開くと、console の window で service が起動し、
既定の browser で WebUI が開く。この起動では、root は `%LOCALAPPDATA%\gevanni`、
port は `8716` となる。console の window を閉じると service が止まる。
provider の認証情報は、service を起動する process の環境変数に設定する。
terminal で認証情報を設定して使う場合は、その terminal から `gev serve` を起動する。
アンインストールしても、生成物と job の記録は残る。

## job、task、artifact と保管庫

REST の API が受け付けた一回の送信を job と呼ぶ。同じ内容を再び送っても、新しい job になる。
service は `iterations` または matrix を一回の生成を表す task の並びに展開する。
task は job の中の番号、確定した parameter と seed、表示用の label、送信の試行と provider の参照を持つ。
一回の生成が返した各出力を artifact と呼び、task の中の順番で識別する。
同じ bytes の出力が二つあっても、artifact は二つのまま残る。

service は artifact の bytes を digestore の保管庫に sha256 を key として置き、
job、task、artifact の記録を `<root>/.gevanni/jobs.sqlite3` に持つ。
artifact の記録は digest、MIME、byte 数、provider が示した拡張子の情報を持つ。
保管庫の layout は `<先頭 2 文字>/<64 文字の sha256>` で、入力にも同じ保管庫を使う。
service は起動時に、`--store-dir`、保存した設定、`<root>/store` の順に保管庫を一つ選ぶ。
`gev serve --store-dir /data/shared-store` で、root の外や filmstrip と共用する保管庫も選べる。

service は、一回の生成の全ての artifact を保管庫に置き、その一覧と task の完了を
SQLite で確定した時だけ task を完了とする。provider の完了と、保管庫への保存の失敗、
記録の確定の失敗は区別して返す。一部の artifact の保存に失敗した task は未完了であり、
新しい送信の試行の出力と前の試行の出力を混ぜない。
job の削除や生成の失敗でも、保管庫へ置き終えた bytes は消さない。

job は `app_id`、`parameters`、任意の `iterations`、`max_concurrency`、`matrix_axes` を持つ。
生成の job に `output_dir`、`slug`、出力の `version` は指定しない。
directory に file が必要な時は、下記の書き出しの操作を使う。

旧い形式の root から記録を移す処理はない。新しい空の directory を `--root` に指定して始める。
旧い形式の記録がある root を指定すると、service は理由と新しい root の案内を返し、
旧い記録を変更せずに起動を止める。

## Python から使う

provider を呼ぶ公開の入口は `gevanni.core` である。`gevanni.server` は全体の job の展開、
保管庫への保存と job queue を扱い、`gevanni.helper` は利用側が選んだ file の補助操作を扱う。
`gevanni.core` は helper、server、CLI に依存せず、helper は server と database に依存しない。
package の root の `gevanni` は公開名を持たない。

```python
from pathlib import Path

from gevanni.core import Job, Session


async def generate():
    job = Job.from_mapping(
        {
            "app_id": "gemini-nano-banana-2.1",
            "parameters": {"prompt": "A friendly robot in a sunlit workshop"},
        },
        base_dir=Path.cwd(),
    )
    async with Session("gemini") as session:
        validation = session.validate(job)  # 認証も通信も不要
        result = await session.run(job)
        for artifact in result.artifacts:
            print(artifact.mime_type, len(artifact.data))
        return validation, result
```

`gevanni.core.Job` は一回の生成の `app_id` と `parameters` を持つ。
`Job.from_json(Path("job.json"))` と `Job.from_mapping(..., base_dir=...)` は同じ検証を行い、
Python からの相対 path の入力を、それぞれ JSON の directory と指定した directory から解決する。
`Session` は `async with` で開いて閉じ、同じ event loop の複数の task から共有できる。
認証情報と HTTP client は最初の request の時に用意し、終了時に client を閉じる。

`await session.run(job)` は完了まで poll し、`await session.fetch(result.reference)` は
状態を一回取得する。`fetch(..., wait=True)` は完了まで待つ。
`await session.cancel(result.reference)` は記録した参照で取り消す。
ID だけで経路が決まる provider は、参照の代わりに ID の文字列も受け付ける。
`Result` は `status`、nullable の `request_id`、参照、metadata、外部出力の受領と、
生成の順を保つ artifact の並びを持つ。artifact は `data` (bytes)、MIME、`extension_hint` を持つ。
core は service の job の ID、task の番号、artifact の順番を割り当てない。

歌詞と説明も `text/plain` の artifact として音声と同じ並びに入る。
provider が file や外部出力を返さずに値だけを返した時は、完了の応答の値を
`application/json` の artifact にする。file、値、外部出力のどれもない完了は失敗として知らせる。

`Session(..., config=GeminiConfig(...))` などに明示の認証情報と接続先を渡せる。
設定の型は `gevanni.core` から import する。明示した項目が環境変数より優先し、
渡さない項目は環境変数で補う。Google の資格情報を渡さない時は ADC の通常の探索を使う。

local の入力は path の文字列に加えて、保管庫の内容を指す object を受け付ける。
Python の呼び出し側は `Session(..., store=store)` に、その内容を持つ保管庫を渡す。

```python
from pathlib import Path

from digestore import Store
from gevanni.core import Job, Session

store = Store(Path("shared-inputs"))
with Path("reference.png").open("rb") as source:
    saved = store.put(source)
reference = {
    "digest": f"sha256:{saved.sha256}",
    "filename": "reference.png",
    "mime_type": "image/png",
}
job = Job.from_mapping(
    {"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "A bird", "images": [reference]}},
    base_dir=Path.cwd(),
)
session = Session("gemini", store=store)
session.validate(job)
```

検証は保管庫の指定、内容の有無、記述の形と model が受け付ける MIME を確かめる。
入力を読む間だけ `Store.materialize` で local の path を借り、使い終わると返す。
job、task の記録、結果の JSON、画像への埋め込みには、入力の元の相対 path または object を保つ。
借りた一時の path は記録しない。

検証の失敗は `JobValidationError.issues`、HTTP の失敗は `APIError.status_code` と
provider の `code`、`message`、通信の失敗は `TransportError.kind` から調べられる。
受理後の失敗は `AcceptedInteractionError` の `request_id`、`status`、`result`、`cause` を持つ。
例外は `GevanniError` でまとめて捕捉できる。provider が返した失敗や取り消しは
例外ではなく `Result.status` で返す。結果、通知、例外は既知の秘密値を伏せる。

`Session.run` の任意の `on_event` は、`GenerationEvent` を受け取る同期または非同期の callable である。
`accepted` は受理の ID が分かった時、`submitted` は upload を含む作成の要求を送り終えた時、
`finished` は結果または例外が確定した時を知らせる。呼び出し側は閉包で自分の管理する生成へ対応づける。
`Session.register_secrets(values)` は、表示から除く秘密値を追加し、`Session.secrets` はその集合の copy を返す。

全体の job を task に展開する Python の application は、`gevanni.server.Job` と
`gevanni.server.Session.expand(job)` を使える。`plan.units` の各 `GenerationUnit` は
`number`、`label`、確定した値を持つ `job` と `parameters` を持つ。
`await session.run_unit(unit)` は、その task の provider の処理を実行して bytes を返す。
`unit.to_json()` と `GenerationUnit.from_json(content, base_dir=..., context=...)` で、
秘密値を伏せた task を書いて読み戻せる。読み戻した task の seed と入力の表記は変わらない。
service はこの展開と provider の操作に、実行枠、保存と SQLite の確定を組み合わせる。
job queue と保存を利用する application は、REST の API を通して job を送れる。

## helper を任意に使う

service は画像への JSON の埋め込みを保管庫に置く前の bytes に行う。
thumbnail、contact sheet、比較の画像、結果の JSON の file は、利用側の app が必要な時に作る。
利用側は `gevanni.helper` の公開の操作へ、読み取り用の path と別の出力先を渡す。

| 操作 | 入力と出力 |
|---|---|
| `write_contact_sheet(paths, path=..., mime_types=...)` | 二つ以上の静止画を半分の寸法にして並べた JPEG |
| `write_thumbnail(source, path=..., mime_type=...)` | 長辺が最大 1024px の JPEG |
| `write_comparison(source, output, path=..., source_mime=..., output_mime=...)` | 入力と生成物の中央を正方形に切り抜き、左右に並べた JPEG |
| `build_result_record(job, result, provider=..., secrets=..., store=...)` | 一回の生成を再実行するための記録 |
| `write_result_json(record, path=..., secrets=...)` | 渡した一回の記録の JSON の file |
| `embed_result_metadata(data, record, secrets=...)` | 記録を埋め込んだ PNG/JPEG の bytes |

```python
from pathlib import Path

from gevanni.helper import write_thumbnail

with store.materialize(saved.sha256, suffix=".png") as source:
    report = write_thumbnail(source, path=Path("preview.jpg"))
```

保管庫から借りた path は読み取り専用として扱い、helper の出力には別の path を選ぶ。
file を作る helper は `HelperReport.paths` と `warnings` を返し、元の生成の状態を変えない。
画像の補助操作には `media` extra の OpenCV、埋め込みには Pillow を使う。
extra がない時や画像を扱えない時は警告を返す。

埋め込みは `schema: "gevanni.result"`、`schema_version: 3` を持つ。
記録は、その画像を作った一つの task の再実行の job、seed、送信と完了の時刻、
入力の sha256 と入力の記述、provider の参照と metadata、`generator` を持つ。
`generator` は `name: "gevanni"`、package の `version`、`provider`、`model` を持つ。
PNG は keyword `gevanni` の iTXt、JPEG は Exif の `UserComment` に ASCII の JSON を置く。
圧縮した画像の data を encode し直さず、秘密値と借りた一時の path は埋め込まない。
容量や形式のために埋め込めない時は、元の bytes と警告を返し、service はその bytes を保管庫に置く。
保管庫の key は埋め込みを終えた後の bytes の sha256 である。

| 記録の形式 | `schema_version` | 主な形 |
|---|---|---|
| v0.14.0 の埋め込み | `1` | path の入力の `input_files` |
| v0.15.0 の埋め込み | `1` | path と保管庫の入力の `input_files` |
| v0.16.0 以降の旧い保存形式 | `2` | path と保管庫の入力の `input_files` |
| job / task / artifact の記録 | `3` | 一つの task の記録。出力先の設定を持たない |

## REST の API を使う

server の依存は optional の extra `server` で入れる。

```bash
gev serve --root ./workspace
```

`--root` の既定は現在の directory、`--host` は `127.0.0.1`、`--port` は `8000`。
`--store-dir` は入力と artifact の保管庫を指定する。省略した時は保存した設定を使い、
設定も無い時は `<root>/store` を使う。
`--max-concurrency` は service 全体で同時に実行する task の上限で、既定は 8。
service はこの上限と各 job の `max_concurrency` を同時に守り、
provider への送信、完了待ち、画像への埋め込み、put と SQLite の確定まで枠を保つ。
待機中も一覧、状態、取り消しを使え、処理中の job の削除は HTTP 409 で拒む。
service は一つの process で動き、終了時は実行中の処理を止めてから session を閉じる。
process の終了や CLI の Ctrl-C は、provider の生成を取り消す操作ではない。

provider の資格情報は、service を起動する process の環境変数に設定する。
例えば、Gemini API のキーを設定してから service を起動する。

```bash
export GEMINI_API_KEY='<your-api-key>'
gev serve --root ./workspace
```

PowerShell では、`export` の代わりに `$env:GEMINI_API_KEY = '<your-api-key>'` で設定する。
CLI は provider の資格情報を読まない。
一覧、schema、job の検証には資格情報も接続先も要らない。
`server` extra を省いた環境でも、core と REST client の CLI を使える。

| 操作 | HTTP | 応答 |
|---|---|---|
| 設定の取得 | `GET /api/settings` | 表示の言語、保存した保管庫の場所、現在の場所と選ばれ方 |
| 設定の保存 | `PUT /api/settings` | 保存後の設定と、現在の保管庫の場所と選ばれ方 |
| provider の一覧 | `GET /api/providers` | `{"providers": [...]}` |
| model の一覧 | `GET /api/providers/{provider}/models` | `{"models": [...]}` |
| parameter の schema | `GET /api/providers/{provider}/schema?model=<app_id>` | JSON Schema |
| job の検証 | `POST /api/providers/{provider}/jobs/validate` | `{"status":"valid","app_id":"..."}` |
| job の受け付け | `POST /api/providers/{provider}/jobs` | HTTP 202 と `id`、`status_url` |
| job の一覧 | `GET /api/jobs` | 新しい順の `jobs` |
| 状態と artifact の一覧 | `GET /api/jobs/{id}` | job と番号順の `tasks` |
| 取り消し | `POST /api/jobs/{id}/cancel` | 更新した状態と task ごとの結果 |
| 明示の取得 | `POST /api/jobs/{id}/fetch` | 未完了の task の取得と保存の結果 |
| 未完了の task の再実行 | `POST /api/jobs/{id}/retry` | HTTP 202 と task ごとの次の操作 |
| job の記録の削除 | `DELETE /api/jobs/{id}` | HTTP 204 |
| artifact の取得 | `GET /api/jobs/{id}/tasks/{task}/artifacts/{number}` | 記録した MIME の bytes |
| artifact の書き出し | `POST /api/jobs/{id}/export` | `id` と root からの相対 path の `files` |
| 入力の upload | `POST /api/uploads` | HTTP 201 と `input`、`size_bytes` |
| root の file の取得 | `GET /api/files/{path}` | file の bytes |
| fal の CDN への upload | `POST /api/providers/fal/uploads` | HTTP 201 と `url` |
| Topaz の費用の見積もり | `POST /api/providers/topaz/jobs/estimate` | provider の JSON |
| Topaz の残高 | `GET /api/providers/topaz/credits` | provider の JSON |

表示の言語と保管庫の場所の設定は、job の記録と同じ SQLite の database に保存する。
`PUT /api/settings` は `{"language":"en","store_dir":"/data/shared-store"}` のように、
送った key だけを変える。値 `null` は未設定に戻す。`language` は空でない文字列、
`store_dir` は絶対 path の文字列を受け付け、不正な値には何も保存せず HTTP 422 を返す。
保管庫の directory は保存時には存在しなくてもよい。

GET と PUT の応答は、例えば次の形になる。

```json
{
  "language": "en",
  "store_dir": {
    "saved": "/data/shared-store",
    "active": "/data/workspace/store",
    "source": "default"
  }
}
```

`source` は、`--store-dir` なら `option`、保存した設定なら `settings`、
root の下の `store` なら `default` となる。保管庫の場所の保存は次の起動で効き、
service は現在の保管庫を使い続ける。service は前の保管庫の bytes を写さず、
切り替えた後は前の保管庫を読まない。前の保管庫にしか無い artifact と入力は、
利用者が新しい保管庫へ写すまで取得できない。設定の保存は job の記録を変えない。

```bash
curl --get http://127.0.0.1:8000/api/providers/fal/schema \
  --data-urlencode 'model=alibaba/qwen-image-3/edit'
curl http://127.0.0.1:8000/api/providers/gemini/jobs/validate \
  -H 'Content-Type: application/json' \
  -d '{"app_id":"gemini-nano-banana-2.1","parameters":{"prompt":"A bird"}}'
```

service は全ての task を送信の前に検証し、local の入力の path は root から解決する。
symlink を解いた後に root の外を指す入力は拒む。
入力の object は、root の外でも設定した保管庫で解決する。

受け付けの `id` は provider の `request_id` とは別の値である。
`status_url` を GET すると、ほかの task の完了を待たずに状態と確定した artifact を取得できる。
task は `number`、`label`、`parameters`、`status`、`attempts`、`provider_result`、
`artifacts`、`error`、`cancellation`、`helper_warnings` を持つ。
artifact は `number`、`digest`、`mime_type`、`size_bytes`、`extension_hint`、
`url`、download 用の `filename` を持つ。外部出力は bytes の代わりに `receipt` を持つ。
file の取得は保管庫から path を借り、応答の送信が終わるまで保つ。Range も同じ経路を使う。

job の状態は task から集め、処理中は `running`、全て完了した時は `completed`、
完了した task と失敗が混在する時は `partial_failure`、完了のない失敗は `failed` とする。
実行中の処理がなく、未完了の task が残る時は `interrupted` などを返す。
provider の完了の後でも保存に失敗した task は `storage_failed`、記録の確定の失敗は
`record_failed` となり、provider の状態は `provider_result` に保つ。

再実行は同じ job の完了していない task だけを処理し、parameter と seed を展開し直さない。
参照で結果を取得できる task は取得を続け、新しい生成を作らない。
新たに生成を送る task は、新しい送信の試行を記録する。
明示の再実行は job の取り消しの求めを解く。重複して再実行しても同じ task を二重に起動しない。
取り消しは未送信の task を `not_submitted` にし、受理済みの生成には provider の取り消しを使う。
完了した task の結果は保ち、取り消しの結果と例外は task ごとに返す。

削除は job と task と artifact の記録を消し、その ID での取得、再実行、書き出しを終える。
再起動の後も削除した job は戻らず、保管庫の bytes とほかの job は保つ。
処理中の job の削除と明示の取得は HTTP 409 で拒む。

再起動の後、service は完了した task を保ち、未完了の task を自動で回復する。
受理の参照がある task は取得を続け、確実に送っていない task と、受理の参照を記録できなかった
task は送る。後者は provider が受理していた場合、二重の生成と課金になる。
Topaz の upload の途中では参照で状態を調べ、進んでいれば取得を続け、upload 待ちや
進み方を決められない状態なら取り消しを試みてから送り直す。
記録した parameter、seed、入力の表記は保つ。再送に必要な秘密値を復元できない task は
送らずに理由を返し、ほかの task の回復を続ける。

```bash
gev_job_id=... # 受け付けの id に置き換える
curl "http://127.0.0.1:8000/api/jobs/${gev_job_id}"
curl -X POST "http://127.0.0.1:8000/api/jobs/${gev_job_id}/retry"
curl -X POST "http://127.0.0.1:8000/api/jobs/${gev_job_id}/fetch"
curl -X POST "http://127.0.0.1:8000/api/jobs/${gev_job_id}/cancel"
curl -X DELETE "http://127.0.0.1:8000/api/jobs/${gev_job_id}"
```

入力の upload は multipart の `file` 欄を受け付ける。
応答の `input` は `digest: "sha256:<hex>"`、元の `filename`、`mime_type` を持つ object である。
その object を job の `images`、`videos`、`documents`、OpenAI の `image`、
fal の入力の URL 欄、Topaz の `source_path` などに渡せる。
WebUI は編集、設定の復元、job の JSON の書き出しを経ても object を保つ。

```bash
curl http://127.0.0.1:8000/api/uploads -F 'file=@reference.png'
```

存在しない job や artifact は HTTP 404、root の外の file の取得は HTTP 403 を返す。
job の検証の失敗は HTTP 422 と `error.type: job_validation`、要求の形式の不正は
HTTP 422 と `error.type: request_validation` で区別し、`issues` に場所と理由を返す。
応答と記録は既知の秘密値を伏せる。`/docs` で OpenAPI の画面を開ける。

Python から app を組み立てる時は、server の extra を入れ、
`from gevanni.server import create_app` と `create_app(Path("workspace"))` を使う。

## artifact を directory に書き出す

job を指定すると、確定した artifact の bytes を service の root の下へ copy できる。

```bash
gev gemini export --job-id <service-job-id> --directory exports
curl -X POST "http://127.0.0.1:8000/api/jobs/${gev_job_id}/export" \
  -H 'Content-Type: application/json' -d '{"directory":"exports"}'
```

`--directory` と JSON の `directory` は、service の root から解決する相対 path である。
CLI を動かす machine の directory ではない。書き出した file は
`exports/<job の ID>/<task の番号>-<artifact の順番>.<拡張子>` に並ぶ。
拡張子は download と同じ MIME と provider の情報から決める。
成功の応答は `{"id":"<job の ID>","files":["exports/<job の ID>/1-1.png", ...]}` とし、
`files` は root からの相対 path を task の番号と artifact の順番の順に持つ。
外部出力の受領だけの artifact は file に含めず、該当する bytes がなければ `files` は空になる。

書き出しは provider を呼ばず、task の状態と保管庫の bytes を変えない。
既存の file と衝突する時は一つも書かずに HTTP 409 で失敗する。別の directory を指定すれば再度書き出せる。
root の外と symlink を使う書き出し先は HTTP 403 で拒む。
書き出しの途中で失敗した場合も、既存の file と保管庫は変えない。

一つの artifact を CLI の machine の file に受け取る時は `download` を使う。

```bash
gev gemini download --job-id <service-job-id> --task 1 --artifact 1 --output image.png
```

`download --output` は CLI 側の新しい file を指定し、既存の file を上書きしない。
WebUI の job の JSON の書き出しは、同じ設定で新しい job を送るための操作であり、
artifact の bytes の書き出しとは別である。

## WebUI を使う

`gev serve --root ./workspace` を起動し、browser で `http://127.0.0.1:8000/` を開くと、
Playground を使える。画面と REST の API は同じ address と port で配信する。
Playground は、全ての job の履歴と最近使った model を置く top page (`/`)、
全ての model を検索して選ぶ Models の画面 (`/models`)、model ごとの画面 (`/models/<provider>/<model>`)、
job ごとの生成結果のページ (`/jobs/<job の ID>`)、表示の言語と保管庫の場所を変える Settings の画面 (`/settings`) に分かれる。
画面の左の menu から、Home、Models、Settings へ移る。
配布 package は build 済みの WebUI を含むため、利用には Python と `server` extra だけが要る。
Node.js と npm の導入や WebUI の build は不要である。

## tailnet の別の machine から使う

利用者は、自分の tailnet に参加した別の machine の browser から WebUI を使える。
gevanni は `127.0.0.1` で待ち受け、同じ host の Tailscale Serve が HTTPS の入口を作る。
WebUI、REST の API、入力と生成物の file は、その一つの入口から配信する。
同じ host の localhost を使う時は、上の起動と操作の手順を使う。

利用者は、tailnet の policy の grants で、接続を許す端末と公開側の TCP 443 を絞る。
次は、一台だけの接続を許す policy の例である。利用者は、例示用の `hosts` の三つの IP を、
接続を許す端末、gevanni の host、接続を許さない試験用の端末の Tailscale IP に置き換え、
既存の policy に設定と test を組み込む。

```json
{
  "hosts": {
    "client-device": "100.100.100.10",
    "gevanni-host": "100.100.100.20",
    "other-device": "100.100.100.30"
  },
  "grants": [
    {
      "src": ["client-device"],
      "dst": ["gevanni-host"],
      "ip": ["tcp:443"]
    }
  ],
  "tests": [
    {"src": "client-device", "proto": "tcp", "accept": ["gevanni-host:443"]},
    {"src": "other-device", "proto": "tcp", "deny": ["gevanni-host:443"]}
  ]
}
```

grants と既存の ACL は許可を足し合わせるため、この狭い grant を足すだけでは、
別の規則が与えた広い許可を取り消せない。利用者は、allow-all を含めた policy 全体で、
許す端末の接続と許さない端末の拒否を test する。`tests` の `deny` は拒否の検証であり、
接続を拒む規則ではない。利用者は、許す端末と許さない端末の両方から、
同じ入口の WebUI、API、file への到達の可否も確かめる。
設定の詳細は [grants の仕組み](https://tailscale.com/docs/features/access-control/grants/grants-explained)、
[grants の構文](https://tailscale.com/docs/reference/syntax/grants)、
[policy の tests](https://tailscale.com/docs/reference/syntax/policy-file#tests) を参照する。

利用者は、`gev serve --root ./workspace` を起動した host で、次を実行する。
利用者は、Tailscale が HTTPS の有効化を案内した場合、その案内に従って設定する。

```bash
tailscale serve --bg --https=443 http://127.0.0.1:8000
tailscale serve status
```

利用者は、`serve status` に表示された HTTPS URL を、接続を許した端末の browser で開く。
`gev serve` の port を変えた時は、Serve の転送先の port も合わせる。
`--bg` の Serve は host の再起動後も共有を再開するが、gevanni の process は別に起動する。
Serve の command の詳細は [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve) を参照する。

service は、GET、HEAD、OPTIONS 以外の method で、`Origin` の header が宛先の origin
(scheme、host、port) と一致しない要求を、処理の前に HTTP 403 で拒む。
service は、`Origin: null` も拒み、`Origin` の無い要求と同じ origin の要求を受け付ける。
service は、uvicorn が信用した proxy の header を処理した後の scheme と `Host` から
宛先の origin を組み、`X-Forwarded-Host` を独自に読まない。
service は、localhost と tailnet に同じ規則を当てる。

`Origin` の無い要求を受け付けるのは、同じ host の CLI と script を同じ手順で使うためである。
この選択は、`Origin` も `Referer` も無い要求を代わりの対策なしに受け付けない
[OWASP の推奨](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html#using-standard-headers-to-verify-origin)
より緩い。browser の form、fetch、no-referrer、sandbox の iframe の試験では、
browser は実際の origin または `null` を送った。古い browser、拡張、途中の装置による
header の除去は未確認であり、`Origin` が取り除かれた要求を service は拒まない。

## CLI から使う

`gev serve` を除く全ての command は、先に起動した `gev serve` の REST client である。
CLI の process は provider の資格情報を読まず、service が資格情報を使う。
service に接続できない時は、接続先と `gev serve` の起動案内を示して失敗する。

service の URL は `--server <URL>`、環境変数 `GEVANNI_SERVER_URL`、
既定の `http://127.0.0.1:8000` の順で決まる。
job は JSON の file で渡し、入力の相対 path は service の root を基準に書く。
CLI は job の path を書き換えずに送る。root の外の path は service が拒む。
WebUI が書き出した job を root に置いて `run` に渡すと、同じ model、parameter、入力で新しい job を送る。
`validate` も同じ service の root と保管庫を使い、provider を呼ばずに全体の job を検証する。

```bash
gev serve --root ./workspace
# 別の terminal から操作する
gev gemini validate -c workspace/job.json
gev gemini run -c workspace/job.json
gev gemini fetch --job-id <service-job-id>
gev gemini cancel --job-id <service-job-id>
gev gemini retry --job-id <service-job-id>
gev gemini export --job-id <service-job-id> --directory exports
gev vertex-ai validate -c workspace/job.json
gev vertex-ai run -c workspace/job.json --server http://127.0.0.1:8000
gev vertex-ai fetch --job-id <service-job-id>
gev vertex-ai cancel --job-id <service-job-id>
```

`run` は受け付けの ID を stderr に出し、service の処理が終わるまで状態を取得する。
CLI の生成も WebUI と同じ受け付けの記録と同時の数の上限に載る。
`--iterations` (`-n`) と `--max-concurrency` は、送る job の値を上書きする。
Ctrl-C は CLI の待機を止め、受け付けの ID を表示して終了する。生成の取り消しは
`cancel --job-id` で明示する。`fetch` と `cancel` は service に記録した job と provider の参照を使う。

`fetch` と `cancel` は `--request-id`、`--config`、`--store-dir` を受け取らない。
`run`、`validate`、`estimate` も `--store-dir` を受け取らない。`--job-id` は service の受け付けの ID であり、
結果の provider の `request_id` とは別の値である。stdout は最後の結果の JSON 一つで、
`id`、全体の `status`、task ごとの状態と artifact の一覧を持つ。
artifact の `url` は service の取得先であり、保管庫の file の path は返さない。
画像への埋め込みの警告は CLI の stderr に表示する。

画像の job の例 (`images` は参照画像がある時に指定する):

```json
{
  "app_id": "gemini-nano-banana-2.1",
  "parameters": {
    "prompt": "A friendly robot in a sunlit workshop",
    "images": [
      "./reference.png"
    ],
    "aspect_ratio": "16:9",
    "image_size": "2K"
  }
}
```

動画の job の例:

```json
{
  "app_id": "gemini-omni-1.2-flash",
  "parameters": {
    "prompt": "A slow camera move through a sunlit workshop",
    "aspect_ratio": "16:9",
    "resolution": "720p",
    "duration": "6s"
  }
}
```

入力の `images` と `videos` は、local の file の path または入力の記述の配列であり、
内容を inline の data として送る。生成の入力の相対 path は service の root から解決する。
Interactions API では、`seed` を指定すると `generation_config.seed` に渡す。
`gev vertex-ai` の画像の model は `seed` に対応せず、指定すると API を呼ぶ前に
検証のエラーになる。`gev gemini` の画像の `seed` は引き続き指定できる。
動画は `background: true`、`store: true` で要求する。

両方の subcommand で使う画像の指定:

| model | `aspect_ratio` | `image_size` | 動画の入力 (`videos`) |
|---|---|---|---|
| `gemini-nano-banana-2.1` | 14 種 | `1K`、`2K`、`4K` | 対応 |
| `gemini-3-pro-image` | 14 種 | `1K`、`2K`、`4K` | 非対応 |
| `gemini-3.1-flash-image` | 14 種 | `"512"`、`1K`、`2K`、`4K` | 対応 |
| `gemini-3.1-flash-lite-image` | 14 種 | `1K` | 対応 |
| `gemini-2.5-flash-image` | 10 種 | 指定できない | 非対応 |

10 種の縦横比は `1:1`、`2:3`、`3:2`、`3:4`、`4:3`、`4:5`、`5:4`、`9:16`、`16:9`、`21:9`。
14 種の model は、これらに `1:4`、`4:1`、`1:8`、`8:1` を加えて指定できる。
`aspect_ratio` と `image_size` は省略できる。`"image_size": "512"` の値は文字列として指定する。
Gemini API の画像の要求は `response_format` の `type: image`、`aspect_ratio`、`image_size` を使う。
Agent Platform は `responseModalities: ["IMAGE"]` と `imageConfig` を使う。
画像と一緒に返る補足の text は保存しない。

例えば、次の job を `gev gemini run -c image.json` で呼ぶと、動画も参照できる
`gemini-3.1-flash-image` で画像を生成する。

```json
{
  "app_id": "gemini-3.1-flash-image",
  "parameters": {
    "prompt": "A friendly robot in a sunlit workshop",
    "aspect_ratio": "16:9",
    "image_size": "512",
    "seed": 42
  }
}
```

`seed` は `gev gemini` の画像で任意に指定できる。ほかの画像の model を使う時は、上表に合わせて `app_id` と `parameters` を替える。
`gev vertex-ai` では `seed` を省く。`gev gemini` の画像では、`seed` を request に渡すが、
各 model での効き方は実測していない。

両方の subcommand の TTS で一人の読み上げを生成する job の例:

```json
{
  "app_id": "gemini-3.8-flash-tts",
  "parameters": {
    "prompt": "こんにちは。今日は良い天気ですね。",
    "voice": "Kore",
    "style": "cheerful and friendly"
  }
}
```

一人の `voice` と `style` は省略できる。

二人の話者による会話を生成する job の例:

```json
{
  "app_id": "gemini-3.8-flash-tts",
  "parameters": {
    "speakers": [
      {
        "name": "Joe",
        "voice": "Puck"
      },
      {
        "name": "Jane",
        "voice": "Kore"
      }
    ],
    "turns": [
      {
        "speaker": "Joe",
        "text": "How was your weekend?"
      },
      {
        "speaker": "Jane",
        "text": "It was great, thanks.",
        "style": "excited"
      }
    ]
  }
}
```

発話ごとの `style` は省略できる。両方の例で `app_id` を `gemini-3.8-flash-lite-tts` に替えることもできる。
`prompt` と (`speakers`、`turns`) はどちらか一方を指定する。
`speakers` は名前が重ならないちょうど二人とし、それぞれの `voice` を指定する。
`turns` には発話を順に並べ、`speaker` は `speakers` の名前に合わせる。
一人の `style` と発話ごとの `style` は、Gemini API では各 text の `annotations` の
`speech_metadata`、Agent Platform では `speechMetadata` に渡し、読み上げる本文に連結しない。
Gemini API は `generation_config.speech_config` に声を、`response_format: {type: audio}` に
出力の種類を指定する。
TTS は、API が返す header 付きの WAV を変換せずに保存する。
欄の対応と音声の形式は [Google の TTS 文書](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/text-to-speech/overview) に従う。

`gev vertex-ai` の Lyria 2 で音楽を生成する job の例:

```json
{
  "app_id": "lyria-002",
  "parameters": {
    "prompt": "A calm acoustic folk song with a gentle guitar melody and soft strings.",
    "negative_prompt": "drums, electric guitar",
    "sample_count": 2
  }
}
```

`negative_prompt` と `sample_count` は省略でき、`sample_count` は 1 から 4 を指定できる。
`prompt` は US English で記述する。`seed` も任意で指定できるが、`sample_count` と同時には指定できない。
例えば、上の例の `sample_count: 2` を `seed: 98765` に置き換えると、seed を使った生成になる。
`seed` を指定した時は、gevanni は `sample_count` を自動で足さない。
`predict` の `instances` に `prompt`、`negative_prompt`、`seed` を、`parameters` に `sample_count` を渡す。
Lyria 2 は、`predictions` に返った本数の WAV を変換せずに保存する。
欄の対応は [Google の Lyria API reference](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/models/lyria-music-generation)、
本数の上限と prompt の言語は [Lyria 2 の model の文書](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/lyria/lyria-002) に従う。

両方の subcommand の Lyria 3 で音楽を生成する job の例:

```json
{
  "app_id": "lyria-3-pro-preview",
  "parameters": {
    "prompt": "A warm acoustic folk song at 100 BPM, about 60 seconds long, with gentle vocals.",
    "images": [
      "./reference.png"
    ]
  }
}
```

`images` は任意の local の参照画像である。`app_id` を `lyria-3-clip-preview` に替えると、短い曲を生成する model を使える。
`gev gemini` では `app_id: lyria-3.5` も指定でき、`images` は 10 枚まで指定できる。
ほかの二つの Lyria の model には、この枚数の上限を当てはめない。
`prompt` は必須で、BPM や曲の長さも prompt の文章で指定する。
画像の相対 path は service の root から解決し、inline の data として送る。
画像の入力の形は [Google の Lyria 3 の生成例](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/music/generate-music) に従う。
`gev vertex-ai` の両 model は `GOOGLE_CLOUD_LOCATION=global` で呼ぶ。
`gev vertex-ai` は `stream: true`、`store: false` で Interactions API を呼び、SSE の応答を最後まで受け取る。
`gev gemini` の Lyria は streaming を使わず、`prompt` と任意の画像を `input` に送る。
両方とも MP3 の音声と、歌詞と説明の UTF-8 の text を artifact として保管庫に保存する。
text の content ごとに一つの artifact を作り、同じ content に届いた歌詞と説明を分割・加工しない。
音声が返らない音楽の応答はエラーになる。`gev vertex-ai` の streaming は、
`interaction.complete` の前に切れた場合もエラーになる。

`run` は service に生成から保存までを依頼し、`fetch` は受け付けの未完了の生成を一回取得する。
未完了の `fetch` は file を作らず `status: in_progress` を返す。
`fetch` と `cancel` は service の記録を使い、手元の job の file を要求しない。
`validate` は service の API を通して、provider の API や認証情報を使わずに job と model の値を検証する。
service は model の出力を artifact として保存する。補助の画像や結果の JSON の file は利用側が任意に作る。
stdout は task と artifact の一覧を indent を付けた JSON で返す。

`gev vertex-ai` の画像・TTS・Lyria 2 と Lyria 3 では、provider の結果に
取得や取り消しのための interaction ID が無く、結果の `request_id` は `null` になる。
service の受け付けの `id` は、同期の API でも必ず持つ。`fetch` は完了して保存済みの
artifact の記録をそのまま返し、新しい生成を送らない。`cancel` も完了済みの結果を保つ。
受理済みで未完了の生成の取得と取り消しには、service が記録した provider の参照を使う。
Python から provider を直接使う時は `gevanni.core.Session.fetch` と `cancel` に
`Result.reference` を渡す。同期の API の参照では、その操作が使えないことを示す例外になる。

CLI が表示する結果の例 (task の詳細は一部省略):

```json
{
  "id": "service-job-id",
  "status": "completed",
  "tasks": [
    {
      "number": 1,
      "status": "completed",
      "provider_result": {"request_id": "image-001", "status": "completed"},
      "artifacts": [
        {
          "number": 1,
          "digest": "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
          "mime_type": "image/png",
          "size_bytes": 12345,
          "url": "/api/jobs/service-job-id/tasks/1/artifacts/1",
          "filename": "service-job-id-1-1.png"
        }
      ]
    }
  ]
}
```

CLI は job の file を書き換えず、受け付けと provider の参照は service の SQLite に記録する。
呼び出す側は `id` を後の `fetch --job-id` と `cancel --job-id` のために保存する。
受け付け後の生成や保存が失敗した時も、結果の JSON は `id` と分かった provider の
`request_id`、task の状態、確定した artifact を持つ。保存に失敗した時は provider の状態が `completed` の
場合もあるため、呼び出す側は終了 code も確認する。
CLI は、通信の失敗で job の送信を自動で繰り返さない。
検証や通信、保存の失敗は終了 code 1、生成の `failed` や `cancelled` などは終了 code 2 で返す。
`cancel` は完了済みの結果を保ち、取り消せた生成と未送信の生成も正常な終了として返す。

service の process に渡す provider の接続先と認証の設定:

| subcommand | 認証 | 接続先を差し替える環境変数 | 既定の接続先 |
|---|---|---|---|
| `gev gemini` | 環境変数 `GEMINI_API_KEY` | `GOOGLE_GEMINI_BASE_URL` | `https://generativelanguage.googleapis.com` |
| `gev vertex-ai` | Google の ADC | `GOOGLE_VERTEX_BASE_URL` | `https://aiplatform.googleapis.com` |
| `gev topaz` | 環境変数 `TOPAZ_API_KEY` | `TOPAZ_BASE_URL` | `https://api.topazlabs.com` |
| `gev fal` | 環境変数 `FAL_KEY` | `FAL_QUEUE_RUN_HOST` | `https://queue.fal.run` |
| `gev litellm` | 環境変数 `LITELLM_API_KEY` | `LITELLM_BASE_URL` | なし (指定が必須) |

`gev vertex-ai` は環境変数 `GOOGLE_CLOUD_PROJECT` を必須とし、`GOOGLE_CLOUD_LOCATION` は
省略時 `global` を使う。`global` 以外を使う場合は、その location に対応する接続先を
`GOOGLE_VERTEX_BASE_URL` にも指定する。gevanni は location から接続先の host を組み立てない。

ADC は、Google Cloud CLI を導入した host で次のように用意する。

```bash
gcloud auth application-default login --no-launch-browser
gcloud auth application-default set-quota-project <project-id>
export GOOGLE_CLOUD_PROJECT=<project-id>
gev serve --root ./workspace
```

利用者の account には対象 project の Agent Platform API の利用権限が必要である。
資格情報は gcloud が管理する file に置かれ、gevanni は `google-auth` で ADC を読む。
長い生成の待ち時間の間も、gevanni は request の前に access token を必要に応じて更新する。
gevanni は認証情報を file や keychain に書き込まない。
生成に使う Gemini の API キーは、`gev serve` を起動する process の環境変数 `GEMINI_API_KEY` に設定する。
service は API キーと access token を応答から伏せ、CLI は service の応答を表示する。
`validate`、fal の `upload`、Topaz の `estimate` と `credits` も service の REST client である。
fal と Topaz の資格情報も `gev serve` の process に渡す。

## Topaz の画像と動画を加工する

`gev topaz` は次の model を使える。

| 入力 | app_id |
|---|---|
| 画像 | `topaz/bloom-2`、`topaz/bloom-creative`、`topaz/bloom-realism` |
| 動画 | `topaz/proteus`、`topaz/astra-2` |
| 動画 (Starlight) | `topaz/starlight-precise-2.5`、`topaz/starlight-precise-2.6`、`topaz/starlight-fast-2`、`topaz/starlight-hq`、`topaz/starlight-mini`、`topaz/starlight-sharp` |

画像の job は、入力を `source_path`、`source_url`、`source_id` のいずれか一つで指定する。
Bloom 2 の `seed` は省略時 2、Bloom Creative と Bloom Realism の `seed` は省略時 1 である。

```json
{
  "app_id": "topaz/bloom-2",
  "parameters": {
    "source_path": "input.png",
    "output_format": "png"
  }
}
```

動画の job は、入力と出力の大きさを次のように指定する。

```json
{
  "app_id": "topaz/proteus",
  "parameters": {
    "source_path": "input.mp4",
    "output_width": 1280,
    "output_height": 720
  }
}
```

入力の大きさ、frame rate、frame 数、長さ、file の大きさと container は、明示した値を保ち、
足りない値を local の動画から補う。動画の読み取りと画像の費用の見積もりには、`media` extra を使う。
extra を省いても library の import、model の schema の取得、動画の情報をすべて明示した job の検証は動く。
生成に使う `media` extra は service の環境にも入れる。
`pip install 'gevanni[server,media]'` または `uv tool install --reinstall 'gevanni[server,media]'` で入れ、
`gev serve --root ./workspace` で起動する。

```bash
gev topaz validate -c job.json
gev topaz estimate -c job.json
gev topaz credits
gev topaz run -c job.json
gev topaz fetch --job-id <service-job-id>
gev topaz cancel --job-id <service-job-id>
```

`gev topaz estimate` も `source_path` に入力の記述を受け付ける。保管庫と local の入力は
service の設定を使う。画像の大きさの読み取りも service が行い、画像の見積もりには
service に `media` extra を入れる。非 express 動画の見積もりは Topaz の `POST video/` を使い、
応答の `requestId` や `estimates` をそのまま返す。

`TOPAZ_BASE_URL` は画像、動画、account の接続先をまとめて差し替える。
Python では `from gevanni.core import TopazConfig` で設定の型を読み込み、
`Session("topaz", config=TopazConfig(api_key=..., base_url=...))` に明示の値を渡せる。
明示した欄は環境変数より優先し、`None` の欄だけを環境変数で補う。
画像は 2 秒ごとに最大 1800 秒、動画は 15 秒ごとに最大 64800 秒待つ。
Python の `Session` の `poll_interval` と `poll_timeout` に明示した値は、model の既定値に優先する。
Python から取得と取り消しを行う時は、生成時に返った `Result.reference` を渡す。
参照は request の ID と model を持つため、画像と動画の取得の経路を区別できる。

動画の `destination_external` は S3 の出力先を指定する。例えば次の欄を `parameters` に足す。

```json
{
  "destination_external": {
    "presigned_url": "https://storage.example.invalid/output.mp4?signature=EXAMPLE"
  }
}
```

S3 の role を使う時は、`presigned_url` の代わりに `bucket_name`、`key`、
`aws_credentials: {role_arn: ..., external_id: ...}` を指定する。
外部への出力が完了すると、gevanni は生成物を download せず、署名や資格情報を含まない
`Result.receipt` を返す。service は外部出力の受領と task の完了を SQLite に記録し、
受領だけの artifact は書き出しの file に含めない。
外部出力を後から取得する時も、外部の出力先を保持した `Result.reference` を `Session.fetch` に渡す。
CLI の `fetch` は service が記録した provider の参照を使うため、
生成時の入力動画を削除した後も、OpenCV を使わずに受領の記録を保存できる。
画像の API が返す消費 `credits` は、`run` と `fetch` の `Result.metadata` に残る。
動画の `express: true` は express の送信を使い、`source_external` で S3 の入力も指定できる。
express の費用は送信後に API が返す `estimates` で調べる。

## LiteLLM の proxy を使う

`gev litellm` は、LiteLLM の proxy を通して次の model を呼ぶ。各 model の `parameters` は、
同じ名前の model を持つ subcommand と同じ欄、既定値、値の範囲を持つ。

| model | 送る API | 同じ定義を持つ subcommand |
|---|---|---|
| `gemini-nano-banana-2.1` (画像) | Interactions API | `gev gemini` |
| `gemini-3-pro-image` (画像) | Interactions API | `gev gemini` |
| `gemini-3.1-flash-lite-image` (画像) | Interactions API | `gev gemini` |
| `gemini-omni-1.2-flash` (動画) | Interactions API | `gev gemini` |
| `gpt-image-2.5-sunburst` (画像) | Images API | `gev openai` |
| `gpt-image-2.5-flare` (画像) | Images API | `gev openai` |
| `gpt-image-2` (画像) | Images API | `gev openai` |

`gev litellm` は既定の接続先を持たない。service の process に、proxy が発行した API キーを
環境変数 `LITELLM_API_KEY`、proxy の接続先を環境変数 `LITELLM_BASE_URL` で渡す。
REST の API の provider の一覧は、二つが共に空でない時だけ `litellm` の認証情報が揃っていると返す。
Interactions API の model は `<LITELLM_BASE_URL>/v1beta/interactions` へ送り、API キーを
header `x-goog-api-key` で渡す。生成の取得と取り消しには、生成した model の名前を
header `x-litellm-model` で添える。Images API の model は `<LITELLM_BASE_URL>/v1/images/generations` と
`<LITELLM_BASE_URL>/v1/images/edits` へ送り、API キーを `Authorization: Bearer` で渡す。

```bash
uv run gev litellm validate -c job.json
uv run gev litellm run -c job.json
uv run gev litellm fetch --job-id <service-job-id>
uv run gev litellm cancel --job-id <service-job-id>
```

Python の `fetch` と `cancel` では、生成結果の `result.reference` を渡す。
request ID だけでは生成した model が分からないため、取得と取り消しを拒む。

## fal.ai を使う

`gev fal` は次の三つの model を queue API で呼ぶ。

| model | 用途 |
|---|---|
| `alibaba/qwen-image-3/text-to-image` | 画像の生成 |
| `alibaba/qwen-image-3/edit` | 画像の編集 |
| `kling/v4/flash/reference-to-video` | 参照画像や動画からの動画の生成 |

```json
{
  "app_id": "alibaba/qwen-image-3/text-to-image",
  "parameters": {
    "prompt": "A small ceramic bird on a plain studio background",
    "seed": 42
  }
}
```

```bash
gev fal validate -c job.json
gev fal run -c job.json
gev fal fetch --job-id <service-job-id>
gev fal cancel --job-id <service-job-id>
gev fal upload reference.png reference.mp4
```

`parameters` の `image_urls`、`video_urls`、`start_image_url` や、`elements` の中の URL の欄には、
公開 URL、local の file の path、または入力の記述を指定する。
gevanni は local の入力を CDN に upload して、
得た URL を送る。生成の相対 path は service の root から解決する。`upload` command は
CLI の local の file の bytes を multipart で service に渡し、service が fal へ送る。
`upload` の file は service の root の外にあってもよい。`upload` command は、
成功した file ごとに元の path と CDN の URL をタブで区切って stdout に返す。個々の失敗は
stderr に示し、残りの file を続け、一つでも失敗があれば終了 code 1 を返す。
CDN の file 名は ASCII 化し、残る文字が無い名前には hash を使う。local の file 名は変えない。
upload は REST API から取得した短命の token で fal の CDN に送る。100 MiB を超える file は
10 MiB ごとの multipart で送る。100 MiB 以下の file で CDN への送信に失敗した時は、
REST API が返す presigned URL への PUT に切り替える。

`FAL_QUEUE_RUN_HOST` は scheme を含まない host 名で指定する。省略時は
`FAL_RUN_HOST` (既定 `fal.run`) に `queue.` を付ける。Python からは
`from gevanni.core import FalConfig` で設定の型を読み、`Session("fal", config=FalConfig(...))`
に渡す。`api_key` と `base_url` の明示の値は環境変数より優先する。
`upload_base_url` は CDN の token の取得と fallback の upload の開始に使う REST の接続先で、
既定は `https://rest.fal.ai`。
`output_expiration_seconds` に正の整数を指定すると、生成の要求に生成物の有効期間の header を付ける。
この二つは Python の設定にだけ指定でき、job の API parameter には含めない。

Python の `fetch` と `cancel` では、生成結果の `result.reference` を渡す。
参照は request ID、model、API が返した操作の URL を保持する。CLI は job の `app_id` を使い、
生成時の `parameters` や local の入力を要求しない。取り消しの受け付けの応答だけでは完了とせず、
状態を取得してから `cancelled` または処理中などの状態を返す。

## License

gevanni は [MIT License](LICENSE) で配布する。
