# gevanni

gevanni は、画像と動画などの生成 API を Python と JSON の job から呼ぶライブラリと、
生成物を file に保存する CLI `gev` を持つ。provider の API ごとに subcommand を持ち、
Gemini API は `gev gemini`、Google Cloud の Agent Platform (旧 Vertex AI) は `gev vertex-ai`、
Topaz Labs の画像と動画の加工 API は `gev topaz`、fal.ai は `gev fal` で呼ぶ。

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

Python 3.12 以上と uv を使う。

## Python から使う

Python の公開の入口は、provider を呼ぶ `gevanni.core` と、保存した file を扱う
`gevanni.helper` である。全体の job の展開と保存は `gevanni.server` が扱う。
各入口は `__all__` で公開名を示す。package の root の `gevanni` は公開名を持たず、
import しても三つの部品を読み込まない。旧い top level と module の import は、
以下の対応に変更する。

| 以前の import と操作 | 現在の場所 |
|---|---|
| `gevanni.Job`、保存先を渡さない `gevanni.Session.run` と `fetch`、`cancel` | `gevanni.core.Job`、`gevanni.core.Session` |
| config、provider の参照、結果、例外、知らせ | `gevanni.core` |
| `Output`、`OutputJob`、全体の `Job` と `StoredJob` | `gevanni.server` |
| 保存先を持つ実行、`run_all`、`run_matrix`、展開と単位の実行 | `gevanni.server.Session` |
| `GenerationPlan`、`GenerationUnit`、`CellResult`、`MatrixResult`、`GenerationBatchError` | `gevanni.server` |
| 保存した `Artifact`、`ExternalReceipt`、生成の位置を持つ `Result` と `GenerationEvent` | `gevanni.server` |
| `gevanni.providers`、`gevanni.models`、`gevanni.http`、`gevanni.inputs` | 各 module を `gevanni.core` 配下へ移す |
| file の補助操作 | `gevanni.helper` |

既存の event loop の中から、次の `generate` を `await generate()` で呼べる。
`Session` は `async with` で開いて閉じ、同じ event loop の複数の task から共有できる。
認証情報と HTTP client は最初の request の時に用意し、終了時に client を閉じる。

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
相対 path の入力をそれぞれ JSON の directory と指定した directory から解決する。
全体の job の `iterations`、matrix、保存先は `gevanni.server.Job` で読む。
`session.validate(job)` は session を開く前にも使える。

`gevanni.core.JobFields` は JSON と mapping の読み込みと入力の基準の directory を持つ
公開の基底型で、`ModelJobFields` は model の `app_id` と検証した入力の記録を加える。
`gevanni.server` は、この二つの型を継承して全体の job と保存先の schema を作る。

`await session.fetch(reference)` は interaction を一回取得し、未完了なら
`status: in_progress` を返す。`wait=True` なら完了まで poll する。
`await session.cancel(reference)` は保持した参照で取り消す。
ID だけで経路が決まる provider では、参照の代わりに ID の文字列も使える。
生成時の job と入力 file は要求しない。`run` は完了まで poll する。

`ValidationResult` は `app_id`、`status`、`request_id` を持つ。
`gevanni.core.Result` は `status`、nullable の `request_id`、順序を保つ `artifacts`、
参照、metadata と外部出力の受領を持つ。各 `Artifact` は `mime_type`、`data` (bytes) と
provider の `extension_hint` を持つ。core の job、結果、例外、知らせは、take、iteration、
cell と保存した file の path を持たない。
歌詞と説明も `text/plain` の bytes として、音声と同じ並びに入る。
provider が file も外部への出力も返さずに値だけを返して完了した時は、text だけの値も含め、
完了の応答の値を JSON の生成物 (`application/json`) として返す。
file も値も外部への出力も無い完了は、受理の後の失敗として知らせる。

全体の job を直接展開して保存する Python の application は、`gevanni.server` の操作を使える。
これらの操作の import に FastAPI と uvicorn は不要である。保存した型は core の型を継承し、
`Artifact` と受領に `file_path`、`Result` に `take`、`iteration`、`cell` を加える。
保存した `Artifact` は bytes を保持しない。CLI の生成の操作は、
REST の API を通してこの service に job を送る。

```python
from pathlib import Path
from gevanni.server import Job, Session


async def generate_and_save():
    job = Job.from_mapping(
        {
            "app_id": "gemini-nano-banana-2.1",
            "parameters": {"prompt": "A friendly robot"},
            "output_dir": "output",
            "slug": "robot",
            "iterations": 2,
        },
        base_dir=Path.cwd(),
    )
    async with Session("gemini") as session:
        return await session.run_all(job, output=job)
```

`gevanni.server.Session.run` と `fetch` は別の `Output` を受け取ることもできる。
同じ event loop の task が同じ保存先を並行に使う時も、各生成物を保存する。
`run_matrix` は、同じ event loop で実体の保存先と version が同じ呼び出しを、
take の選択から保存の終わりまで順番に処理する。別の `Session` からの呼び出しも同じ順番に従う。
後続の呼び出しは、先行の全 cell が済んでいれば次の take を使い、一部だけ済んでいれば
同じ take の残りの cell を送る。別の保存先と version は待たせない。
この調停は同じ event loop の task の間に適用し、別の event loop や process の間には適用しない。
`MatrixResult.cells` の各 `CellResult.job` は単独実行用の全体の job で、既知の秘密値を伏せる。
JSON の生成物もほかの生成物と同じ規則で保存し、matrix の再実行で済みの証拠になる。

以下の展開と単位の実行は `gevanni.server.Session` の操作である。
生成を一つずつ実行する呼び出し側は、`Session.expand(job, output=...)` と
`await Session.run_unit(unit, on_event=..., stop=...)` を使える。`expand` は認証や通信をせずに
全 cell と外部の出力先の重複を検証し、parameter と自動の seed を確定した `GenerationPlan` を返す。
`plan.units` で各 `GenerationUnit` の `iteration`、`cell`、`coords`、`job`、`parameters` を調べられる。
保存先を持つ matrix は、plan の context に入る時に共有の take と済みの cell を確かめる。
呼び出し側は `skipped` の単位を実行せず、残りの単位の終了まで context を開いておく。
`run_all`、`run_matrix` と REST の service も、同じ展開と単位の実行を使う。

```python
from gevanni.server import GenerationUnit


async def run_individually(session, job, output=None):
    async with session.expand(job, output=output) as units:
        for unit in units:
            if unit.skipped:
                continue
            content = unit.to_json()
            restored = GenerationUnit.from_json(
                content,
                base_dir=job.base_dir,
                output_base_dir=output.base_dir if output is not None else job.base_dir,
                context={"parameters": unit.job.parameters},
            )
            result = await session.run_unit(restored)
            print(unit.iteration, unit.cell, result.status)
```

`to_json()` は入力と保存先の path の元の表記、確定した parameter と seed、生成の位置を持ち、
既知の秘密値を伏せる。`from_json` は入力の基準の `base_dir`、必要なら別の保存先の基準の
`output_base_dir`、秘密値を補う元の単位の job の欄の mapping `context` を受け取る。
読み戻した単位の実行でも seed を割り当て直さない。provider の資格情報は実行する `Session` に渡す。
`run_unit` の結果と例外は、通常の型と属性に加えて `iteration` と `cell` を持つ。
通知にも単位の元の位置を使う。保存先を省く時は folder と cell の job を作らず、bytes と MIME を返す。

local の入力の欄は、path の文字列に加えて、内容の sha256 を指す入力の記述を受け付ける。
記述は `digest` (`sha256:` と小文字の 16 進 64 文字)、元の `filename`、`mime_type` を持つ object とする。
Python の呼び出し側は `Session(..., store=Store(...))` に、その内容を持つ digestore の保管庫を渡す。

```python
from pathlib import Path

from digestore import Store
from gevanni.core import Job, Session

store = Store(Path("shared-inputs"))
with Path("reference.png").open("rb") as source:
    stored = store.put(source)
reference = {
    "digest": f"sha256:{stored.sha256}",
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
内容を読む操作は必要な間だけ `Store.materialize` で path を借りる。
借りる名前には元の filename の拡張子を付け、拡張子が無ければ MIME から決める。
借りた path は context の中だけで有効で、context を抜けると消える。
job、生成の単位の JSON、matrix の cell の job、結果の JSON と画像の埋め込みには、
入力の記述をそのまま残す。結果の `input_files` には `input` の記述と `sha256` を記録する。
公開された結果の helper に未検証の job を渡す時も、`store=store` を渡せる。

CLI の検証、見積もり、生成の入力は service に設定した保管庫を使う。外部の保管庫は、例えば
`gev serve --root workspace --store-dir /data/shared-inputs` で指定する。
保管庫の既定は `<root>/store` であり、client の command は `--store-dir` を受け取らない。

`Session("gemini", config=GeminiConfig(...))` と
`Session("vertex-ai", config=VertexAIConfig(...))` に明示の設定を渡せる。
`GeminiConfig` の欄は `api_key` と `base_url`、`VertexAIConfig` の欄は
`project`、`location`、`base_url`、`credentials` (google-auth の Credentials) である。
設定の型も `gevanni.core` から import する。渡した項目が環境変数より優先し、`None` の項目だけを
下記の環境変数で補う。`credentials=None` は ADC の通常の探索を使う。
環境変数を書き換える必要はなく、別の session と値を共有しない。
同じ session の ADC の初期化と token の refresh は直列に行い、HTTP request は並行に送れる。

検証の失敗は `JobValidationError` の `issues` (各 `ValidationIssue` の `location` と `message`)、
HTTP の失敗は `APIError` の `status_code`、provider の `code` と `message` から調べられる。
通信の失敗は `TransportError` の `kind`、受理後の処理の失敗は `AcceptedInteractionError` の
`request_id`、最後の `status`、`result`、`cause` から調べられる。
これらと認証・local 処理の失敗は `GevanniError` でまとめて捕捉できる。
例外の message と構造化した詳細は、その session の API キーと取得した token を伏せる。
provider が返す `failed` や `cancelled` は例外にせず `Result.status` で返す。

`gevanni.core.Session.run` の任意の `on_event` は、`gevanni.core.GenerationEvent` を受け取る
同期または非同期の callable である。`kind == "accepted"` は provider の受理の ID が
分かった時点、`submitted` は upload を含む全ての作成の要求を送り終えた時点、
`finished` は一回の生成の結果または例外が確定した時点で呼ばれる。
Topaz の動画も、accept と upload の前に受理を知らせる。同期の API が ID を返さない時は
`submitted` と `finished` を知らせる。`event.job` は元の provider の job、
`event.result` は結果、`event.error` は確定した型付きの例外である。
呼び出し側は callback の閉包を使って自分が管理する生成と知らせを対応づけられる。
非同期の通知は待ってから処理を続ける。通知先の例外は生成の結果と参照を変えず、
通知には既知の秘密値を伏せた値を渡す。

`gevanni.server.Session` は通知を元の単位へ対応づけ、`GenerationEvent.iteration` と
`cell` を加える。`event.job` は自動の seed を含む単独実行用の全体の job である。
server は保存まで終えてから `finished` を知らせる。REST の service はその後に
helper と sha256 の確定を終えてから生成物を公開し、同時の数の枠を解放する。
server は、単位の確定した model の parameter を、公開の
`core.Session.run(job, parameters=validated_model, on_event=...)` へ渡す。
`parameters` を渡さない時は core が検証し、渡した時は provider と model に対応する
parameter の型を確かめ、違う型を送る前に拒む。これにより、再開時も既定値と seed を割り当て直さない。

呼び出し側が記録から復元した秘密値は、`core.Session.register_secrets(values)` に登録できる。
core は parameter と provider の設定から分かった秘密値、provider が更新した token、
登録した値を一つの集合に持ち、結果、JSON の生成物、知らせと例外から除く。
`gevanni.server` は、単位の JSON を読み戻した時の context の秘密値もこの操作で登録する。
`Session.secrets` は、呼び出し側の表示のために、登録した集合の copy を返す。

`run_all` と `run_matrix` の任意の `stop` には `asyncio.Event` を渡せる。
呼び出し側が `stop.set()` を呼ぶと、実行枠を得た後の未送信の生成は provider へ送られず、
`status == "not_submitted"`、`request_id is None` の `Result` と `finished` の通知になる。
返り値の順序は変わらず、呼び出し全体は送信済みの生成の終了を待つ。
受理済みの生成はそのまま動き、呼び出し側が通知の `event.result.reference` を
`Session.cancel` に渡して取り消せる。Python の task の取り消しは provider を取り消さず、
`cancelled` の結果も作らない。`cancelled` は provider が確かめた状態にだけ使う。

## 保存した結果の helper

`gevanni.core` は生成物を bytes で返す。`gevanni.server.Session` の保存の操作は、
helper を呼ばずに生成物を保存し、REST の service が保存の後に helper を使う。
保存した結果に補助の画像と結果の JSON を加え、PNG と JPEG に結果の記録を埋め込む時は、`gevanni.helper` の公開関数 `write_result_helpers` を呼ぶ。
CLI の `run` と `fetch` は、service が保存と helper を終えた結果を表示する。
matrix の `run` も、新たに保存した成功の cell ごとに helper を呼ぶ。一部の cell が失敗しても成功の cell に helper を使い、再開で送らなかった cell の補助 file は書き直さない。

```python
from gevanni.server import Session
from gevanni.helper import write_result_helpers


async def generate_with_helpers(job, output):
    async with Session("gemini") as session:
        result = await session.run(job, output=output)
        report = write_result_helpers(
            job,
            result,
            provider="gemini",
            output=output,
            folder=result.artifacts[0].file_path.parent,
            secrets=session.secrets,
        )
        return result, report
```

`folder` は保存済みの一つの take の folder を指定する。cell ごとに保存する呼び出し側も、
その cell の folder と結果を渡せる。preview と結果の JSON の helper は、生成物と入力を変更しない。
埋め込みの helper は、保存した PNG と JPEG の metadata を変更し、圧縮した画像の data と入力を保つ。
用途を選ぶ時は、次の四つの関数を個別に呼べる。

| 関数 | 書く file |
|---|---|
| `write_contact_sheet(result, folder=...)` | 生成物が二つ以上の静止画だけの時、末尾の batch 番号を除いた stem の `_contact.jpg`。各画像を半分の寸法にし、格子に並べる |
| `write_thumbnails(result, source_image=..., folder=...)` | local の入力の静止画と、各生成物の `_source_thumb.jpg`、`_thumb.jpg`、`_diff.jpg`。thumbnail の長辺は最大 1024px。比較は入力と生成物の中央を正方形に切り抜き、1024px 四方で左右に並べる |
| `write_result_json(job, result, output=..., folder=..., secrets=...)` | `<identity>.json`。一回分の job と `results` の記録 |
| `embed_result_metadata(job, result, provider=..., output=..., folder=..., secrets=...)` | 保存した PNG と JPEG の生成物の metadata を更新する。PNG は keyword `gevanni` の iTXt、JPEG は Exif の `UserComment` |

静止画は JPEG、PNG、WebP、TIFF (`.tif` / `.tiff`) などを対象にする。
生成物の MIME、または入力や MIME の無い生成物の拡張子から画像を判定する。
OpenCV で読めない画像の形式は、補助 file を書かずに警告を返す。JPEG の品質は 90 とする。
`write_result_helpers` は job の画像・file・path・URL の入力欄に local の静止画が一つある時、
その画像を比較の入力に選ぶ。ほかの名前の入力欄を使う呼び出し側は `source_image=Path(...)` を渡す。
入力の thumbnail も生成物と同じ folder に書き、入力の directory には書かない。
生成物が動画や音声を含む時は contact sheet を書かない。

`identity` は、`output_dir` の親が `G-0001_demo` のような名前ならその名前、それ以外は `slug`。
結果の JSON は元の job の parameter を使い、使った seed を反映する。
入力の file と `output_dir` の path は、job に書いた値のまま残し、絶対 path に書き換えない。
REST の API の service では、相対 path の基準は service の root となる。
`iterations` は 1 とし、matrix の設定を含めない。`results` は `request_id`、seed、
`submitted_at`、`completed_at`、metadata を持ち、同じ file に書く時は記録を追記する。
`input_files` は path の入力について、job に書いた `path` と実際の内容から計算した
`sha256` (小文字の 16 進 64 文字) を持つ。保管庫の入力については `input` の記述と
その digest の `sha256` を持つ。URL と data URI は含めない。

```json
{
  "input_files": [
    {"path": "inputs/source.png", "sha256": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"}
  ]
}
```

入力の file を読めない時は、結果の JSON と画像への埋め込みの記録を書かず、警告を返す。
`write_result_json` と `write_result_helpers` の任意の引数 `identity_output` は、
結果の JSON の名前だけを決めるために使う。省略時は `output` の identity を使う。
service の matrix は元の job を `identity_output` に渡し、cell の job を `output` に渡す。
JSON の中の保存先、slug、version と parameter は cell の内容を保つ。
再投入では同じ service の root と入力の file を使う。take の folder にある結果の JSON を
CLI の config に渡した時も、入力と保存先の相対 path は service の root から解決する。
helper に渡す job が元の `parameters` の欄を欠く時は、
再実行できる job の内容を作る入力が無いため、結果の JSON を書かずに警告を返す。
`parameters: {}` を明示した job は結果の JSON を書く。
生成ごとの送信と完了の時刻は `Result.metadata` に UTC の時差付き ISO 8601 で入る。
`fetch` で元の送信時刻を得られない時、JSON の `submitted_at` は `null` とする。
`write_result_json` と `write_result_helpers` は、時刻を明示する `submitted_at` と `completed_at` も受け付ける。
helper は認証情報を読み込まない。呼び出し側は既知の秘密値を `secrets` に渡し、JSON から伏せる。

画像に埋め込む JSON は、結果の JSON と同じ記録に `schema: "gevanni.result"`、
`schema_version: 2`、`generator` の object を加えたもの。job の `version` (出力の version) とは別に識別する。
`schema_version` の `2` では、`input_files` の要素は path の入力の `{"path", "sha256"}` と、
保管庫の入力の記述の `{"input": {"digest", "filename", "mime_type"}, "sha256"}` の二つの形を取り、
再実行できる job の local の入力の欄も入力の記述の object を取りうる。公開した版と埋め込みの形の対応は次のとおり。

| 公開した版 | `schema_version` | `input_files` の要素の形 |
|---|---|---|
| v0.14.0 | `1` | `{"path", "sha256"}` だけ |
| v0.15.0 | `1` | `{"path", "sha256"}` と `{"input", "sha256"}` |
| v0.16.0 から | `2` | `{"path", "sha256"}` と `{"input", "sha256"}` |

v0.15.0 の埋め込みは `schema_version` だけでは v0.14.0 の形と見分けられない。gevanni は保存済みの画像の埋め込みを書き直さない。
`generator` は、生成した platform を推定する手がかりとして次の欄を持つ。

| 欄 | 内容 |
|---|---|
| `name` | `"gevanni"` |
| `version` | 生成物を保存した gevanni の package の version。実行時に package の metadata から取得する |
| `provider` | `gev <subcommand>` と同じ provider の名前 (`gemini`、`vertex-ai`、`fal`、`topaz`、`openai` など) |
| `model` | job の `app_id` |

`embed_result_metadata` と `write_result_helpers` の呼び出し側は、必須の引数 `provider` に
実際に生成した provider の名前を渡す。CLI と REST の API の service も同じ名前を渡す。
`generator` は画像への埋め込みだけに加える。

PNG の JSON は UTF-8、JPEG は `b"ASCII\0\0\0"` の文字識別子に続く ASCII の JSON
(日本語などは JSON の escape) とする。JPEG の `UserComment` は Exif sub-IFD の tag `0x9286` にある。
PNG は iTXt の chunk を挿入し、JPEG は Exif の APP1 の segment を差し替える。
画像を encode し直さず、既存の Exif のほかの tag、ICC、orientation を保つ。
JPEG は Exif 全体 (`Exif\0\0` の 6 bytes を含む) が 65,533 bytes を超える時、
元の画像を変更せずに警告を返す。JSON の本文が使える容量はほかの Exif の tag の大きさによって減る。
Pillow が thumbnail の directory (Exif の IFD1) を保持して書き出せないため、IFD1 を持つ JPEG も
元の画像を変更せずに警告を返す。この時も結果の JSON の file に記録を残す。
PNG と JPEG 以外の生成物や補助の preview には埋め込まない。

`embed_result_metadata` は、結果の JSON の file を作らずに使え、今の生成一件の記録を埋め込む。
`write_result_helpers` は、結果の JSON には前の `results` に今の生成を追記し、
各画像の `results` にはその画像を作った生成だけを持たせる。
入力の path、`output_dir`、`input_files` は同じ記録を使い、
画像への埋め込みにだけ `schema`、`schema_version`、`generator` を加える。
結果の JSON の file が書けない時も、画像には今の生成の記録を埋め込める。
読み戻した記録から job を再実行する時は、`schema`、`schema_version`、`generator` を除いた JSON を job の file として渡す。

`HelperReport`、`HelperWarning` と個別の関数も `gevanni.helper` から import する。
各関数は `HelperReport` を返す。`paths` は書いた補助 file と metadata を更新した生成物の Path の tuple、
`warnings` は書けなかった file の `HelperWarning(file_path, message)` の tuple。
元の `Result` と生成の状態は変えず、CLI は警告を stderr に示す。
preview には `uv sync --extra media` で入る OpenCV、埋め込みには同じ extra の Pillow が要る。
`media` extra が無い時も import と生成・保存、結果の JSON は使え、画像の helper は警告を返す。

## REST の API を使う

server の依存は optional の extra `server` で入れる。

```bash
uv sync --extra server
uv run --extra server gev serve --root ./workspace
```

配布 package から使う時は `pip install 'gevanni[server]'` で入れ、
`gev serve --root ./workspace` で起動する。`--root` の既定は現在の directory、
`--host` の既定は `127.0.0.1`、`--port` の既定は `8000`。
`gev serve --root ./workspace --host 127.0.0.1 --port 8080` のように変えられる。
`--store-dir` は入力の保管庫の directory を受け取り、既定は `<root>/store`。
`gev serve --root ./workspace --store-dir /data/shared-inputs` のように、root の外や
filmstrip など別の app と同じ保管庫を指定できる。
Python の factory では `create_app(root, store_dir=Path("/data/shared-inputs"))` と指定する。
service は保管庫へ置き終えた内容を、生成の失敗や受け付けの記録の削除の時にも消さない。
`--max-concurrency` は service 全体で同時に実行する生成単位の上限で、正の整数を受け取り、
既定は `8`。Python の `create_app(root, max_concurrency=8)` でも指定できる。
service は受け付けと provider をまたいでこの上限と各 job の `max_concurrency` を同時に守る。
単位の作成、完了待ち、保存、helper、生成物の sha256 と byte 数の確定まで枠を持ち、
明示の `fetch` の取得と保存も同じ上限に数える。実行を待つ job も一覧と状態を取得し取り消せる。
待っている間と `fetch` の処理中も、記録の削除は HTTP 409 で拒む。
service は一つの process で動き、`WEB_CONCURRENCY` の指定があっても process を増やさない。
終了時に service は動いている生成の task を止めて待ち、各 provider の `Session` と HTTP client を閉じる。
task を止めることは、provider の生成を取り消すことではない。

service は、その host の利用者と WebUI が使う local の API であり、利用者の認証を持たない。
provider の資格情報は service の process が環境変数から読む。開発では、例えば
`nf secret exec --key GEMINI_API_KEY -- uv run --extra server gev serve --root ./workspace`
で child process にだけ渡す。一覧、schema と job の検証には資格情報も接続先も要らない。
`server` extra を省いた環境でも、`gevanni.core` と REST client としての CLI を使える。

| 操作 | HTTP | 応答 |
|---|---|---|
| provider の一覧 | `GET /api/providers` | `{"providers": ["gemini", "vertex-ai", "topaz", "fal"]}` |
| model の一覧 | `GET /api/providers/{provider}/models` | `{"models": ["app_id", ...]}` |
| parameter の schema | `GET /api/providers/{provider}/schema?model=<app_id>` | model の定義から得た JSON Schema |
| job の検証 | `POST /api/providers/{provider}/jobs/validate` | `{"status": "valid", "app_id": "..."}` |
| fal の CDN への upload | `POST /api/providers/fal/uploads` | multipart の `file` を受け取り、HTTP 201 と `{"url": "..."}` |
| Topaz の費用の見積もり | `POST /api/providers/topaz/jobs/estimate` | JSON の job を受け取り、provider の見積もりの JSON |
| Topaz の残高 | `GET /api/providers/topaz/credits` | provider の残高の JSON |
| 生成の受け付け | `POST /api/providers/{provider}/jobs` | HTTP 202 と `{"id": "...", "status_url": "/api/jobs/..."}` |
| 状態と結果の取得 | `GET /api/jobs/{id}` | 全体の状態と、生成ごとの位置、job、結果、例外、helper の警告 |
| 取り消し | `POST /api/jobs/{id}/cancel` | 更新した状態と、生成ごとの取り消しの結果または例外 |
| 再起動の後の取得 | `POST /api/jobs/{id}/fetch` | 記録済みの未完了の生成を一度ずつ取得し、保存した結果 |
| 入力の upload | `POST /api/uploads` | HTTP 201 と `{"input": {"digest": "sha256:<hex>", "filename": "reference.png", "mime_type": "image/png"}, "size_bytes": 123}` |
| file の取得 | `GET /api/files/{path}` | file の bytes と `Content-Type` |

`{provider}` は CLI の subcommand と同じ名前を使う。fal.ai など `/` を含む app_id は
schema の query parameter で渡す。次は schema の取得と job の検証の例である。

```bash
curl --get http://127.0.0.1:8000/api/providers/fal/schema \
  --data-urlencode 'model=alibaba/qwen-image-3/edit'
curl http://127.0.0.1:8000/api/providers/gemini/jobs/validate \
  -H 'Content-Type: application/json' \
  -d '{"app_id":"gemini-nano-banana-2.1","parameters":{"prompt":"A bird"},"output_dir":"output","slug":"bird"}'
```

REST の API に渡す JSON の job にも、`output_dir` と `slug` を指定する。
service はすべての matrix の cell を送信前に検証する。job の相対 path は root を基準に解決し、
path で指定した local の入力と保存先が symlink を解いた後に root の外を指す時は job を拒む。
入力の記述は、root の外でも設定した保管庫で解決する。

状態の取得で返す各 local の生成物は、`path` と `mime_type` に加え、helper を終えた後の
file の `sha256` と `size_bytes` を持つ。生成物はこれらの値の確定後に返し、値を受け付けの記録に残す。
ほかの生成が動いていても、確定した生成物は取得できる。helper の警告があっても残った file の値を返す。
file を読めない時は、その生成の `artifact_errors` に path と理由を返し、生成の状態を保つ。
外部の出力先への受領の記録には生成物の sha256 と byte 数を付けない。
`gevanni.core` の入力と、Python から直接呼ぶ `gevanni.server.Session` の保存先には、この REST の制限を加えない。

生成は、検証が通った時点で HTTP 202 と受け付けの `id` を返す。これは provider の
`request_id` とは別の ID である。例えば、上の検証の例の URL を
`/api/providers/gemini/jobs` に変えて送ると、生成を受け付ける。返った `status_url` を
GET すると、ほかの生成の完了を待たずに、完了した生成や失敗した生成の結果を取得できる。
`iterations`、`max_concurrency`、`matrix_axes`、自動の seed、保存の名前と take は
ライブラリと同じ規則で扱う。

状態の応答の `generations` は iteration または matrix の cell の順に並ぶ。
各項目の `iteration` または `cell` が生成の位置を、`coords` が matrix の値の組を示す。
`job` はその生成の job で、自動の seed と保存先を含む。
`result` は参照が分かる前は `null` であり、分かった後は次の値を持つ。

| 欄 | 内容 |
|---|---|
| `request_id`、`status`、`provider_status` | provider の ID、共通の状態、provider が返した状態の語 |
| `reference` | `request_id`、model、取得と取り消しの URL、`can_fetch`、`can_cancel`、外部の出力先 |
| `metadata`、`take` | 自動の seed、送信と完了の時刻など、保存した take |
| `artifacts` | `path` (root からの相対 path) と `mime_type`。中身は `/api/files/{path}` で取得する |
| `receipt` | 外部への出力の受領の記録 (`destination`、`metadata`、保存した記録の `path`) |

生成の `finished` は、その実行から結果または例外を受け取ったことを示す。
生成の終了の判定には provider の終端の状態と、`completed` の時は生成物または受領の記録の
保存が済んだことも要る。`requires_action`、`requires_continuation` や、provider の
完了の後に download または保存に失敗した生成は、明示の取得と取り消しの対象に残る。
`error` は例外を表し、provider が返した `failed`、`rejected`、`cancelled` は
例外ではなく `result.status` に残る。HTTP の失敗は `api_error` と HTTP の status、
code、message などを持ち、受理の後の失敗は `accepted_interaction` と `cause` を持つ。
受け付けの実行前の失敗は応答の先頭の `error` に残る。
matrix の実行が終わると、保存済みで送らなかった cell は `skipped: true` と `take` を持つ。
保存の後に helper を呼び、書かなかった file の警告を `helper_warnings` に返す。
helper の警告は生成の状態を変えない。

全体の `status` は、生成の task が動いている間は `running`、すべて成功または
保存済みなら `completed`、例外や失敗があり成功もある時は `partial_failure`、
成功が無い失敗は `failed` とする。task が動いておらず未確定の生成が残る時は
`interrupted` とする。それ以外は生成の共通の状態 (`cancelled` など) を返し、
複数の状態が混在する時は `finished` を返す。

取り消しは未送信の生成を送らずに終え (`not_submitted`)、受理済みの生成には
provider の取り消しを使う。各生成の `cancellation` に、その操作の `result` と
`error` を返す。取り消しを受け付けたという応答だけでは `cancelled` にしない。
保存済みの結果は保ち、同期の結果の取り消しが使えない時や provider が取り消しを
拒んだ時も、その事実を生成ごとに返す。

service は root の SQLite の database `.gevanni/jobs.sqlite3` に、受け付けと
各生成の参照、job、保存先、既知の metadata、結果を、秘密値を伏せて記録する。
root に受け付けごとの JSON の file (`.gevanni/jobs/{id}.json`) の記録がある時は、
起動の時にその記録を database へ一度だけ移す。service は生成の単位ごとに、
確定した parameter と seed、take と cell の配置、送信ごとの開始と送り終え、
受理の参照、利用者の取り消しの意図も記録する。

再起動すると、service は受理済みの生成の取得と保存を自動で再開し、
確実に未送信の生成と、受理の参照を記録できなかった生成を送る。
元の要求を provider が受理していた場合、送り直しは二重の生成と課金になる。
Topaz の動画の upload の途中で止まった生成は、その参照で状態を調べ、
処理が進んでいれば取得を続け、upload 待ちや進捗を決められない状態なら、
前の送信の取り消しを試みてから送り直す。取り消し中なら取り消しを重ねない。
利用者の取り消しの意図は、新しい送信より優先する。

回復は記録した seed と元の take/cell の配置を保ち、保存済みの file を失わずに結果へ
結び直す。完了済みの兄弟と skipped の生成は処理し直さない。回復も新しい job と
明示の取得と同じ同時実行の上限に数え、一覧と状態は処理の途中でも取得できる。
job に書いた署名付き URL などの秘密値は記録しないため、再送に必要な秘密値を
再起動の後に用意できない生成は送らず、その理由を生成のエラーに残す。
ほかの生成と、秘密値を要しない受理済みの生成の取得は続ける。

明示の `fetch` は記録にある未完了の生成を一度ずつ取得し、元の入力の file が無くても
記録した保存先に保存できる。取り消しも記録した参照を使う。
受け付けの記録の形式に互換は保たない。前の version の root は引き継がず、
新しい root から始めてよい。
動いている job に `fetch` を呼ぶと HTTP 409 を返すので、
通常の実行中は `status_url` を GET する。
JSON として読めない記録は、起動時の警告と log に path を出し、その file を残して
ほかの記録を読む。正常な受け付けは取得と取り消しを続けられる。

```bash
gev_job_id=... # 受け付けの id に置き換える
curl "http://127.0.0.1:8000/api/jobs/${gev_job_id}"
curl -X POST "http://127.0.0.1:8000/api/jobs/${gev_job_id}/cancel"
curl -X POST "http://127.0.0.1:8000/api/jobs/${gev_job_id}/fetch"
```

画像、動画、PDF は multipart の `file` 欄で upload できる。
service は、設定した保管庫へ内容の sha256 を key にして保存する。
同じ内容は一つだけを置き、応答には upload ごとの元の filename と MIME を持たせる。
返った `input` の object は、そのまま job の `images`、`videos`、`documents` の各要素、
OpenAI の `image`、fal.ai の入力の URL 欄、Topaz の `source_path` などに指定できる。
WebUI もこの object を使い、編集、試行の設定の復元、JSON への書き出しを経ても保持する。

```bash
curl http://127.0.0.1:8000/api/uploads -F 'file=@reference.png'
```

path で指定する入力と保存先は、symlink を解いた後も root の下にある必要がある。
入力の記述は設定した保管庫でだけ解決し、保管庫が root の外でも受け付ける。
既存の `uploads/` の file を指す path も、引き続き入力として使える。

存在しない provider、model、file は HTTP 404、root の外の file の取得は HTTP 403 を返す。
job の検証の失敗は HTTP 422 と `error.type: job_validation`、JSON、query、multipart の
形式の不正は HTTP 422 と `error.type: request_validation` で区別する。
両方の検証の失敗は `error.issues` に `location` と `message` を持つ。
応答は既知の資格情報を伏せ、request の検証の失敗に元の入力や例外の context を写さない。
`/docs` では API の OpenAPI の画面を開ける。

Python から app を組み立てる時は、server の依存を入れた環境で次を使う。

```python
from pathlib import Path
from gevanni.server import create_app

app = create_app(Path("workspace"))
```

## WebUI を使う

`gev serve --root ./workspace` を起動し、browser で `http://127.0.0.1:8000/` を開くと、
Playground を使える。画面と REST の API は同じ address と port で配信する。
配布 package は build 済みの WebUI を含むため、利用には Python と `server` extra だけが要る。
Node.js は開発で WebUI を変更する時に使う。build 済みの WebUI が無い source の環境では、
server は警告を出し、REST の API を起動する。

WebUI を開発する時は、Node.js と npm を用意し、`webui/` で次を実行する。

```bash
npm ci
npm run dev
```

別の terminal で `gev serve --root ./workspace` を起動する。
Vite の開発用 server は `/api` を `http://127.0.0.1:8000` に proxy する。
test と TypeScript の型検査を含む build も `webui/` で実行する。

```bash
npm test
npm run build
```

`npm run build` は `src/gevanni/server/webui/` の内容を置き換える。
WebUI の source を変更した時は、この directory の変更も commit する。
公開前は repository の root で次を実行し、一時 directory に build し直した結果と、
package に入れる WebUI の file 名と bytes が一致することを確かめる。
この検査は package の WebUI を書き換えず、不一致があれば終了 code 1 を返す。

```bash
python scripts/check_webui.py
```

Python の wheel と sdist の build は Node.js や npm を呼ばず、保存済みの WebUI を収録する。

## CLI から使う

`gev serve` を除く全ての command は、先に起動した `gev serve` の REST client である。
CLI の process は provider の資格情報を読まず、service が資格情報を使う。
service に接続できない時は、接続先と `gev serve` の起動案内を示して失敗する。

service の URL は `--server <URL>`、環境変数 `GEVANNI_SERVER_URL`、
既定の `http://127.0.0.1:8000` の順で決まる。
job は JSON の file で渡し、入力と保存先の相対 path は service の root を基準に書く。
CLI は job の path を書き換えずに送る。root の外の path は service が拒む。
WebUI が書き出した job を root に置いて `run` に渡すと、同じ入力と保存先で生成する。
`validate` も同じ service の root と保管庫を使い、provider を呼ばずに全体の job を検証する。

```bash
uv sync --extra server
uv run --extra server gev serve --root ./workspace
# 別の terminal から操作する
uv run gev gemini validate -c workspace/job.json
uv run gev gemini run -c workspace/job.json
uv run gev gemini fetch --job-id <service-job-id>
uv run gev gemini cancel --job-id <service-job-id>
uv run gev vertex-ai validate -c workspace/job.json
uv run gev vertex-ai run -c workspace/job.json --server http://127.0.0.1:8000
uv run gev vertex-ai fetch --job-id <service-job-id>
uv run gev vertex-ai cancel --job-id <service-job-id>
```

`run` は受け付けの ID を stderr に出し、service の処理が終わるまで状態を取得する。
CLI の生成も WebUI と同じ受け付けの記録と同時の数の上限に載る。
`--iterations` (`-n`) と `--max-concurrency` は、送る job の値を上書きする。
Ctrl-C は CLI の待機を止め、受け付けの ID を表示して終了する。生成の取り消しは
`cancel --job-id` で明示する。`fetch` と `cancel` は service に記録した job と provider の参照を使う。

`fetch` と `cancel` は `--request-id`、`--config`、`--store-dir` を受け取らない。
`run`、`validate`、`estimate` も `--store-dir` を受け取らない。`--job-id` は service の受け付けの ID であり、
結果の provider の `request_id` とは別の値である。stdout は最後の結果の JSON 一つで、
`id`、生成ごとの状態と保存先を持つ。結果の `file_path` は service の root を基準にした相対 path である。
保存の後の helper は service が使い、警告は CLI の stderr に表示する。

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
  },
  "output_dir": "./output",
  "slug": "robot",
  "version": 1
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
  },
  "output_dir": "./output",
  "slug": "workshop"
}
```

入力の `images` と `videos` は、local の file の path または入力の記述の配列であり、
内容を inline の data として送る。生成の入力と `output_dir` の相対 path は、service の root から解決する。
`version` は省略時 1。Interactions API では、`seed` を指定すると `generation_config.seed` に渡す。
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
  },
  "output_dir": "./output",
  "slug": "robot"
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
  },
  "output_dir": "./output",
  "slug": "greeting"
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
  },
  "output_dir": "./output",
  "slug": "dialogue"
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
  },
  "output_dir": "./output",
  "slug": "music"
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
  },
  "output_dir": "./output",
  "slug": "folk-song"
}
```

`images` は任意の local の参照画像である。`app_id` を `lyria-3-clip-preview` に替えると、短い曲を生成する model を使える。
`gev gemini` では `app_id: lyria-3.5` も指定でき、`images` は 10 枚まで指定できる。
ほかの二つの Lyria の model には、この枚数の上限を当てはめない。
`prompt` は必須で、BPM や曲の長さも prompt の文章で指定する。
画像は既存の job と同じく JSON の directory から相対 path を解決し、inline の data として送る。
画像の入力の形は [Google の Lyria 3 の生成例](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/music/generate-music) に従う。
`gev vertex-ai` の両 model は `GOOGLE_CLOUD_LOCATION=global` で呼ぶ。
`gev vertex-ai` は `stream: true`、`store: false` で Interactions API を呼び、SSE の応答を最後まで受け取る。
`gev gemini` の Lyria は streaming を使わず、`prompt` と任意の画像を `input` に送る。
両方とも MP3 の音声と、歌詞と説明の UTF-8 の `.txt` を共通の保存先に保存する。
text の content ごとに一つの `.txt` を作り、同じ content に届いた歌詞と説明を分割・加工しない。
音声が返らない音楽の応答はエラーになる。`gev vertex-ai` の streaming は、
`interaction.complete` の前に切れた場合もエラーになる。

`run` は service に生成から保存までを依頼し、`fetch` は受け付けの未完了の生成を一回取得する。
未完了の `fetch` は file を作らず `status: in_progress` を返す。
`fetch` と `cancel` は service の記録を使い、手元の job の file を要求しない。
`validate` は service の API を通して、provider の API や認証情報を使わずに job と model の値を検証する。
service は model の media を保存した後に、結果の JSON と、条件に合う補助の画像を作る。
stdout は model の生成物の path と状態を indent を付けた JSON で返す。

`gev vertex-ai` の画像・TTS・Lyria 2 と Lyria 3 では、provider の結果に
取得や取り消しのための interaction ID が無く、結果の `request_id` は `null` になる。
service の受け付けの `id` は、同期の API でも必ず持つ。`fetch` は完了して保存済みの
生成物をそのまま返し、新しい take を作らない。`cancel` も完了済みの結果を保つ。
受理済みで未完了の生成の取得と取り消しには、service が記録した provider の参照を使う。
Python から provider を直接使う時は `gevanni.core.Session.fetch` と `cancel` に
`Result.reference` を渡す。同期の API の参照では、その操作が使えないことを示す例外になる。

Interactions API の結果の例:

```json
{
  "id": "service-job-id",
  "request_id": "image-001",
  "takes": [
    {
      "take": 1,
      "request_id": "image-001",
      "batches": [
        {
          "batch": 1,
          "file_path": "output/v1-1/robot_v1-1-1.png"
        }
      ]
    }
  ],
  "status": "completed"
}
```

take は出力先の既存の take folder の最大値に 1 を足す。version が変わっても通算する。
CLI は job の file を書き換えず、受け付けと provider の参照は service の SQLite に記録する。
呼び出す側は `id` を後の `fetch --job-id` と `cancel --job-id` のために保存する。
受け付け後の生成や保存が失敗した時も、結果の JSON は `id` と分かった provider の
`request_id`、状態、保存先を持つ。保存に失敗した時は provider の状態が `completed` の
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

`gev vertex-ai` は環境変数 `GOOGLE_CLOUD_PROJECT` を必須とし、`GOOGLE_CLOUD_LOCATION` は
省略時 `global` を使う。`global` 以外を使う場合は、その location に対応する接続先を
`GOOGLE_VERTEX_BASE_URL` にも指定する。gevanni は location から接続先の host を組み立てない。

開発で使う ADC は、Google Cloud CLI を導入した host で次のように用意する。

```bash
gcloud auth application-default login --no-launch-browser
gcloud auth application-default set-quota-project <project-id>
export GOOGLE_CLOUD_PROJECT=<project-id>
uv run --extra server gev serve --root ./workspace
```

利用者の account には対象 project の Agent Platform API の利用権限が必要である。
資格情報は gcloud が管理する file に置かれ、gevanni は `google-auth` で ADC を読む。
長い生成の待ち時間の間も、gevanni は request の前に access token を必要に応じて更新する。
gevanni は認証情報を file や keychain に書き込まない。
生成に使う Gemini の API キーは、秘密値の管理の仕組みから `gev serve` の process の環境変数にだけ渡す。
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
  },
  "output_dir": "output",
  "slug": "bloom"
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
  },
  "output_dir": "output",
  "slug": "proteus"
}
```

入力の大きさ、frame rate、frame 数、長さ、file の大きさと container は、明示した値を保ち、
足りない値を local の動画から補う。動画の読み取りと画像の費用の見積もりには、`media` extra を使う。
extra を省いても library の import、model の schema の取得、動画の情報をすべて明示した job の検証は動く。
生成に使う `media` extra は service の環境にも入れ、例えば
`uv run --extra server --extra media gev serve --root ./workspace` で起動する。

```bash
uv run gev topaz validate -c job.json
uv run gev topaz estimate -c job.json
uv run gev topaz credits
uv run gev topaz run -c job.json
uv run gev topaz fetch --job-id <service-job-id>
uv run gev topaz cancel --job-id <service-job-id>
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
`Result.receipt` を返す。local の保存先がある時は take の folder に `.external.json` を書く。
再開では、新しい記録と移行前の `.external.yaml` の有無を済みの証拠とし、記録の内容を読み込まない。
外部出力を後から取得する時も、外部の出力先を保持した `Result.reference` を `Session.fetch` に渡す。
CLI の `fetch` は job の `destination_external` から外部の出力先を復元するため、
生成時の入力動画を削除した後も、OpenCV を使わずに受領の記録を保存できる。
画像の API が返す消費 `credits` は、`run` と `fetch` の `Result.metadata` に残る。
動画の `express: true` は express の送信を使い、`source_external` で S3 の入力も指定できる。
express の費用は送信後に API が返す `estimates` で調べる。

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
  },
  "output_dir": "./output",
  "slug": "bird"
}
```

```bash
uv run gev fal validate -c job.json
uv run gev fal run -c job.json
uv run gev fal fetch --job-id <service-job-id>
uv run gev fal cancel --job-id <service-job-id>
uv run gev fal upload reference.png reference.mp4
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
三つの最小の job の例は `tests/fixtures/fal/` にある。

開発用の検査:

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```

test の並列数は host の構成と共有資源の割当に合わせて `pytest -n` に渡す。
