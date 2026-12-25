# Runway の画像、3D、recipe のスキーマ突合

SP-GEVANNI-215 と SP-GEVANNI-165 の対象は 12 path の 51 件。2026-12-25 JST に取得した公開 OpenAPI の SHA-256 は `b41b01829f87dee5b13e321728f40a9fcc4b39558779ec28409a409bf6cfd2d8`。欄の数は provider が送信時に入れる `model` を除く。欄の名前、型、既定値、列挙値、範囲、必須性は、公開 OpenAPI から抽出した [fixture](runway-openapi-models.json) と登録後の schema を `test_runway_representative_schemas_match_public_openapi` で比較する。`multi_shot_video` は 1 件として数え、両方の入力分岐を比較する。 [公開 OpenAPI](https://docs.dev.runwayml.com/openapi.json) [API Reference](https://docs.dev.runwayml.com/api/)

| POST の path | 登録数 |
| --- | ---: |
| `/v1/text_to_image` | 33 |
| `/v1/image_upscale` | 2 |
| `/v1/image_to_vector` | 1 |
| `/v1/text_to_mesh` | 3 |
| `/v1/image_to_mesh` | 5 |
| `/v1/recipes/*` の対象 7 path | 各 1 |

## モデルごとの照合

「宣言」は型、スキーマの制約、入力の媒体種別の検査を指す。欄の組の検査は [画像・3D・recipe のテスト](../test_runway_image.py) にあり、公開されるモデル一覧と UI 用の情報は [REST のテスト](../test_server_runway_image.py) で確かめる。

| Model ID | 欄 | 説明文・入力ガイドの条件と確認 |
| --- | ---: | --- |
| `text_to_image/gen4_image_turbo` | 5 | UTF-16 で 1000 code units。参照画像 1〜3 件は宣言で検査。 |
| `text_to_image/gen4_image` | 5 | 既存の定義で UTF-16 で 1000 code units を検査。参照画像は任意。 |
| `text_to_image/gpt_image_2` | 6 | 宣言 |
| `text_to_image/gemini_image3.1_flash` | 4 | 出力数は数値 1 または 4。真偽値を拒否。 |
| `text_to_image/muse_image` | 5 | 宣言 |
| `text_to_image/seedream5_pro` | 6 | 宣言 |
| `text_to_image/seedream5_lite` | 6 | 宣言 |
| `text_to_image/grok_imagine_image_2` | 6 | `edit: true` に参照画像が必要。 |
| `text_to_image/gemini_image3.1_flash_lite` | 4 | 出力数は数値 1 または 4。真偽値を拒否。 |
| `text_to_image/gemini_image3_pro` | 4 | 出力数は数値 1 または 4。真偽値を拒否。 |
| `text_to_image/gpt_image_2_5_flare` | 6 | 宣言 |
| `text_to_image/gpt_image_2_5_sunburst` | 6 | 宣言 |
| `text_to_image/bria_fibo_1_5` | 5 | 宣言 |
| `text_to_image/bria_fibo_edit_1_5` | 5 | 具体的な出力比率に参照画像が 2 件以上必要。 |
| `text_to_image/ideogram_4_0` | 5 | 宣言 |
| `text_to_image/ideogram_4_5` | 8 | 精密編集、マスク、編集範囲、参照画像、`very_low`、横長サイズの組み合わせを検査。 |
| `text_to_image/seedream5_flash` | 5 | 宣言 |
| `text_to_image/nano_banana_2.1` | 5 | 宣言 |
| `text_to_image/recraft_v4_1_flash` | 7 | 宣言 |
| `text_to_image/recraft_v4_1_vector` | 4 | 宣言 |
| `text_to_image/ideogram_vector` | 5 | `ratio` の値は `auto`。画像からのトレースは別の endpoint。 |
| `text_to_image/gpt_image_2_6_sunburst` | 10 | GIF・SVG と参照画像、GIF と `auto` 比率、GIF 専用欄、JPEG と透過背景を検査。 |
| `text_to_image/gpt_image_2_6_flare` | 10 | GIF・SVG と参照画像、GIF と `auto` 比率、GIF 専用欄、JPEG と透過背景を検査。 |
| `text_to_image/seedream5_pro_layers` | 5 | 参照画像 1 件を宣言。手元の file と data URI では PNG と JPEG 系の MIME を検査。 |
| `text_to_image/seedream5.5` | 6 | 透過背景と JPEG の組み合わせを拒否。PNG が必要。 |
| `text_to_image/seedream5.5_layers` | 5 | 参照画像 1 件を宣言。手元の file と data URI では PNG と JPEG 系の MIME を検査。 |
| `text_to_image/minimax_h3_image` | 5 | 宣言 |
| `text_to_image/gemini_2.5_flash` | 3 | 宣言 |
| `text_to_image/ideogram_4_6` | 11 | 精密編集、マスク、編集範囲、背景、参照画像と `magicPrompt`、4K と `very_low` の組み合わせを検査。 |
| `text_to_image/nano_banana_3` | 8 | `ratio` またはマスクが必要。マスク時の参照画像は 1 件。SVG のマスク、解像度、出力個数を検査。公開版で追加。 |
| `text_to_image/nano_banana_3_layers` | 2 | 参照画像 1 件を宣言。公開版で追加。 |
| `text_to_image/krea_image_3` | 7 | 宣言。公開版で追加。 |
| `text_to_image/muse_image_2` | 5 | 参照画像の `tag` の重複を拒否。`tag` の省略は重複に数えない。公開版で追加。 |
| `image_upscale/magnific_precision_upscaler_v2` | 6 | 宣言 |
| `image_upscale/nano_banana_3_upscale` | 2 | 宣言。公開版で追加。 |
| `image_to_vector/ideogram_vector` | 2 | 画像 1 件を宣言。SVG の出力は代替の provider で検査。 |
| `text_to_mesh/tripo3d_h3_1` | 10 | `faceLimit` は `geometryQuality` が `standard` (既定) の時に 1,500,000 まで。空白以外の文字を含む指示が必要。GLB の出力は代替の provider で検査。 |
| `text_to_mesh/tripo3d_h3_5` | 11 | `faceLimit` は `geometryQuality` が `standard` (既定) の時に 2,000,000 まで。空白以外の文字を含む指示が必要。公開版で追加。 |
| `text_to_mesh/hunyuan_3d_3_1_pro` | 4 | 空白以外の文字を含む指示が必要。`Geometry` と PBR を併用不可。 |
| `image_to_mesh/tripo3d_h3_1` | 11 | `faceLimit` は `geometryQuality` が `standard` (既定) の時に 1,500,000 まで。複数画像では正面から必要数までの連続した視点を重複なしで指定。 |
| `image_to_mesh/tripo3d_h3_5` | 12 | `faceLimit` は `geometryQuality` が `standard` (既定) の時に 2,000,000 まで。複数画像では正面から必要数までの連続した視点を重複なしで指定。公開版で追加。 |
| `image_to_mesh/hunyuan_3d_3_1_pro` | 4 | 正面を含む重複なしの視点が必要。`Geometry` と PBR を併用不可。 |
| `image_to_mesh/trellis_2` | 6 | 宣言 |
| `image_to_mesh/seed3d_3_0` | 4 | 正面を含む重複なしの視点が必要。`texture: false` では `textureResolution` を指定不可。公開版で追加。 |
| `recipes/ad_localization` | 3 | 宣言 |
| `recipes/marketing_stock_image` | 5 | 宣言 |
| `recipes/product_ad` | 8 | 宣言 |
| `recipes/product_campaign_image` | 3 | 宣言 |
| `recipes/product_swap` | 7 | 各素材の媒体と入力個数を宣言。元の映像の長さと参照画像の角度は媒体の内容に依存。 |
| `recipes/multi_shot_video` | 7 + 7 | `mode` ごとの必須欄と余分な欄、`custom` の shot の秒数の合計、両 mode の `firstFrame.uri` のローカル画像の upload と音声の拒否を検査。 |
| `recipes/product_ugc` | 8 | 画像の縦横比は媒体の内容に依存。 |

## 入力条件の根拠

- 画像の精密編集の規則は OpenAPI の `preciseEdit`、`maskUri`、`contextWindow`、`ratio`、`quality` の説明を使う。参照画像の有無が Ideogram 4.5 の横長 1K サイズを決める。Ideogram 4.6 は `maskUri` または `preciseEdit` がある時に元の画像に合わせ、`background` を受け付けない。窓の座標と順序は検査し、画像に対する窓の範囲とマスクの画素は Runway が検査する。 [API Reference](https://docs.dev.runwayml.com/api/#tag/Start-generating/paths/~1v1~1text_to_image/post)
- GPT Image 2.6 と Seedream 5.5 の出力形式の規則、および Seedream のレイヤー分解の入力形式は入力ガイドを使う。Seedream の URL と `runway://` の入力は媒体の中身の取得を要する。Nano Banana 3 の SVG の入力規則は OpenAPI の説明を使う。SVG の出力では Runway が背景を選び、思考の設定は medium になる。 [入力ガイド](https://docs.dev.runwayml.com/assets/inputs/) [公開 OpenAPI](https://docs.dev.runwayml.com/openapi.json)
- Muse Image 2 の `tag` の一意性は入力ガイドの Muse Image 2 の節を使う。 [入力ガイド](https://docs.dev.runwayml.com/assets/inputs/#muse-image-2-inputs)
- Tripo と Hunyuan の視点と文の条件は入力ガイドを使う。Tripo の `faceLimit` と `geometryQuality` の条件は OpenAPI の `faceLimit` の説明を使い、H3.5 の上限はモデルガイドの 3D 節も同じ値を書く。Hunyuan の PBR の条件は料金ガイド、Seed3D の視点とテクスチャの条件は OpenAPI の説明を使う。Tripo の PBR は `texture: false` でもテクスチャを有効にする。 [入力ガイドの 3D 節](https://docs.dev.runwayml.com/assets/inputs/#3d-mesh-inputs) [モデルガイドの 3D 節](https://docs.dev.runwayml.com/guides/models/#3d-mesh-generation) [料金ガイドの 3D 節](https://docs.dev.runwayml.com/guides/pricing/#3d-generation-pricing) [公開 OpenAPI](https://docs.dev.runwayml.com/openapi.json)
- `multi_shot_video` の shot の合計は、指定した `duration` と比べ、省略時は説明文の 10 秒と比べる。生成要求の送信時は、省略した `duration` を省略したまま渡す。テスト用の代替の provider は `auto` と `custom` が同じ recipe の path を使い、JSON に `model` を足さないことを確認する。 [API Reference](https://docs.dev.runwayml.com/api/#tag/Recipes)
- 画像の画素数、マスクの画素の意味、画像や動画の縦横比、動画の長さ、外部 URL の媒体形式、機能へのアクセスは Runway 側で判定する。ローカルの入力の MIME と JSON から判断できる欄の組は送信前に検査する。 [入力ガイド](https://docs.dev.runwayml.com/assets/inputs/)

## 資料の版と実 API

公開版で追加した 8 件は上の表に記した。固定版にだけある対象の組は 0 件。両方にある 43 件の欄の制約に差はなかった。固定版にある `/v1/generate/mesh` の視点の数と公開版の差は router の入力に関する記録で、この表の 3D の endpoint とは別の path。 [Runway の固定版 OpenAPI](https://github.com/runwayml/openapi/blob/0e1a8daa5e22c1b921ac061cc393ad8605e3332c/openapi.json)

現在の公開資料どうしが同じ欄の条件に相反する指定をする例は、上の対象で確認されなかった。実 API では、2026-12-25 に `text_to_mesh/tripo3d_h3_5` の job (`texture: false`、`pbr: false`) を 1 件送り、GLB を 1 個受け取った。消費 credits は 30。ほかの対象は送っていない。
