# Runway 動画モデルの公開仕様との照合

SP-GEVANNI-215 と SP-GEVANNI-165 の確認を、公開 OpenAPI の取得日 2026-12-21 JST の版で行った。
SHA-256 は `e9e4e81ad4fb297b6d5ac85d16d710eebcc905d675aea3fa9b5dd314371fc9e5`。
2026-12-25 JST の版 (SHA-256 `b41b01829f87dee5b13e321728f40a9fcc4b39558779ec28409a409bf6cfd2d8`) との差は「2026-12-25 の版との差」に記し、fixture と `muse_video_2` の行はこの版に合わせた。
[公開 OpenAPI](https://docs.dev.runwayml.com/openapi.json) · [Runway 入力ガイド](https://docs.dev.runwayml.com/assets/inputs/#video-inputs)

各組の欄、型、既定値、列挙値、範囲、必須の欄を [schema fixture](runway-openapi-models.json) と [schema 比較](../test_runway.py) で照合した。
公開 OpenAPI が配列の要素を `{}` とする箇所では、説明文に従って `promptImage[].uri` や `referenceVideos[].uri` の入力を解決する。
欄の組み合わせは [検証テスト](../test_runway_video.py) が欄の位置と診断を確認する。
Kling O3 の `image_to_video` と `video_to_video` では、`references` に指定した単一の URI または手元の画像を 1 枚と数え、配列は要素数で数える。

| endpoint | 組数 |
| --- | ---: |
| `/v1/image_to_video` | 35 |
| `/v1/text_to_video` | 35 |
| `/v1/video_to_video` | 21 |
| `/v1/video_upscale` | 2 |
| `/v1/video_to_hdr` | 1 |
| `/v1/character_performance` | 1 |
| `/v1/avatar_videos` | 1 |
| 合計 | 96 |

## 説明文の照合方法

対象は2026-12-21 JST 取得の [OpenAPI](https://docs.dev.runwayml.com/openapi.json)、
[入力ガイド](https://docs.dev.runwayml.com/assets/inputs.md) の動画節（177〜253行）、
[モデルガイド](https://docs.dev.runwayml.com/guides/models.md) の対象モデル一覧と解説。
入力ガイドの SHA-256 は `65a38cdbbf3ffc4ae232d3fafb4da42e0c9222d720608f512ab196b50edc36e2`、
モデルガイドは `654d7ef59b67c77d4bdfece1587ef5c37e0a38984ffc5043eee50098015d6b33`。

| 資料 | 文ごとの行数 | 対応範囲 |
| --- | ---: | --- |
| OpenAPI | 693 | 7経路の POST と要求の各欄。入れ子と配列の分岐を含む。2026-12-25 の版で増えた文を除く |
| 入力ガイド | 161 | 動画節。動画から音声を作る3文は対象外として記載 |
| モデルガイド | 136 | モデル一覧、PixVerse、Kling、HappyWan、Seedance の各節 |
| 合計 | 990 | 別掲の共通 URI 7文と非推奨の属性1件を除く |

1行は原文の1文、またはガイド中の表のデータ1行に対応する。型、任意性、既定値、出力条件も含めた。
リンク案内、料金だけの文、操作例とコード例、表の見出しは数えない。
OpenAPI の同一経路・同一欄の同じ文は対象モデルをまとめた。掲載した文の出現箇所は延べ2,423件。
位置の「文」は段落の行内または description 内での順番。配列の添字は0から数える。

- 「宣言」は [モデルの定義](../../src/gevanni/core/providers/_runway_video.py) と [Gen-4 の定義](../../src/gevanni/core/providers/_runway_gen4.py) の該当欄を指す。各モデルの JSON Schema と [公開版の抜粋](runway-openapi-models.json) を `test_runway_representative_schemas_match_public_openapi` が照合する。`model` は `test_runway_registers_every_video_model` が登録名を確認する。同じ文が複数経路に及ぶときはその経路が持つ欄を使う。
- 「規則」は [動画の規則](../../src/gevanni/core/providers/_runway_video_rules.py)、[共通の宣言](../../src/gevanni/core/providers/_runway_models.py)、Gen-4 の定義に置く。検証名は [動画のテスト](../test_runway_video.py) と [共通テスト](../test_runway.py) に対応する。各規則に付けたテスト名は、同じ規則や宣言を共有するモデルの代表例を含む。実測は末尾の「実 API の応答」と「資料間の差に対する追加の実 API 試験」を参照する。
- 「送信前は判定外」はその理由に該当する部分だけを指す。たとえば参照動画の本数は検証し、映像の尺や容量は調べない。ファイルと data URI の MIME を検証できる一方、リモートの中身は取得しない。説明だけにある既定値は Runway が省略時に適用する。job に補う値は公開 schema の default に従う。

### 2026-12-25 の版との差

2026-12-21 と 2026-12-25 の公開 OpenAPI をプログラムで比べた。この文書の96組のうち、schema と説明文が変わった組は `text_to_video/muse_video_2` だけだった。
増えた `referenceVideos` と `referenceAudio` の条件は、入力ガイド (SHA-256 `515e2629dbbb7a664f044f3d7b1202a014442e680cf35188bc894402b2eb8175`) の「Muse Video 2 reference inputs」と「Muse Video 2 reference audio」、
モデルガイド (SHA-256 `286b679bd6ef45d20228e7d60b228f12df8f6867455f894333e22a6392b2c9c2`) の「Muse Video 2 references」の2026-12-25 の版で確かめた。

| 位置 | 制約の要旨 | モデル ID の末尾 | 扱い |
| --- | --- | --- | --- |
| `promptText` 文2 | 画像は @tag、動画と音声は @Video1 や @Audio1 で指す | `muse_video_2` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| `referenceVideos` 文1 | 参照動画は5本まで。文中では @Video1 などで指す | `muse_video_2` | 宣言 `referenceVideos`（`test_runway_muse_video_limits_reference_videos_and_audio`） |
| `referenceVideos` 文2 | 各4秒以上、合計30秒以内 | `muse_video_2` | 送信前は判定外（実際の尺が必要） |
| `referenceVideos` 文3 | 出力の比率に合わせて拡大縮小と切り抜きを行う | `muse_video_2` | 送信前は判定外（生成後の結果で決まる） |
| `referenceVideos.items.type`、`referenceAudio.items.type` | 要素ごとに `video` と `audio` が必須 | `muse_video_2` | 宣言 `StrictTypedVideoReference`、`StrictAudioReference`（`test_runway_muse_video_limits_reference_videos_and_audio`） |
| `referenceVideos.items.uri`、`referenceAudio.items.uri` と各 `anyOf` | HTTPS、アップロード URI または5 MBまでの base64 data URI | `muse_video_2` | 宣言 `VideoURI`、`AudioURI` と `_validate_uri` |
| `referenceAudio` 文1 | MP3 または WAV を5本まで。文中では @Audio1 などで指す | `muse_video_2` | 宣言 `referenceAudio` と規則 `muse_audio_formats`（`test_runway_muse_video_reference_audio_formats`） |

### 送信前に確認できる範囲

- Kling 4 系では英字 A–Z、a–z が ASCII に収まるため、非 ASCII の各 Unicode コードポイントを非英語の1文字と数える。ASCII の空白・記号・数字はどちらの言語にも現れるため、非英語の合計には加えない。資料は文字の分類や混在時の換算係数を定義していないため、これは実装上の近似である。非 ASCII 部分だけで上限を超える場合は空白・改行・英字が混ざっても拒む。その部分が上限以内なら、混在文には公開 schema の総文字数上限だけを適用する。
- PixVerse の一意性は指定したタグ同士をそのまま比較する。省略は数えない。同じ型を使う Muse Video 2 ではタグの書式だけが指定されている。
- Aleph では全画像が同じ入力動画を使う。入力長を `D` 秒として `2 ≤ D ≤ 30`、`seconds ≤ D`、`start_seconds ≤ at × D < end_seconds` を同時に満たせるか調べる。`at = 0` は常に先頭。成立する長さが残る場合は媒体を開かずに受け付ける。
- 空の参照配列はその宣言が許す場合に参照0件として扱う。文中で画像などを呼ぶ記法は生成の指示で、提供元は自然文の全体に適用する構文を定めていない。

## 共通 URI の補足

[入力ガイドの49〜63行](https://docs.dev.runwayml.com/assets/inputs.md) も共通宣言の根拠として別に示す。
`ImageURI`、`VideoURI`、`AudioURI` は種類、URI 形式と長さを宣言する。data URI の上限は5,242,880文字。
`_validate_uri` による base64 の印・MIME・HTTPS ホストの検査は共通実装 `2550729` にある。
動画モデル単独での照合時点ではこの変更が未統合のため、共通宣言と組み合わせた検証は統合時に lead が行う。

| 位置 | 制約の要旨 | モデル ID | 扱い |
| --- | --- | --- | --- |
| 51–53 行 | データを base64 にして要求内に渡せる | data URI を持つ全81組 | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| 53–55 行 | アップロードを省けるがサイズ上限が小さい | data URI を持つ全81組 | 宣言 `ImageURI/VideoURI/AudioURI（data分岐のmaxLength）` |
| 57 行 | 特記がなければ URL 欄で data URI を使える | data URI を持つ全81組 | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| 59–60 行 | 媒体に合う MIME の指定が必要 | data URI を持つ全81組 | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| 60–61 行 | JPEG なら image/jpg のような MIME を指定する | data URI を持つ全81組 | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| 62 行 | base64 の指定が必要 | data URI を持つ全81組 | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| 62–63 行 | `data:content/type;base64,` の形で始める | data URI を持つ全81組 | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |

## 非推奨の属性

この欄には description がない。宣言では文字列を受け付け、非推奨の表示は照合対象に含めない。

| 位置 | 制約の要旨 | モデル ID | 扱い |
| --- | --- | --- | --- |
| `/v1/video_to_video` `ratio.deprecated` | 旧 ratio は非推奨の文字列。拡張用には targetAspectRatio がある | `video_to_video/aleph2` | 宣言 `ratio,targetAspectRatio` |

## 入力ガイドの動画節

| 位置 | 制約の要旨 | モデル ID | 扱い |
| --- | --- | --- | --- |
| 179 行 文1 | ratio が出力の寸法を決める | `ratio` 欄のある全82組 | 宣言 `ratio` |
| 183 行 文1 | 1280×720と720×1280に限定 | `text_to_video/gen4.5` | 宣言 `ratio` |
| 185 行 文1 | 横3種、縦3種（672×1584を含む）、正方形の7種 | `image_to_video/gen4.5` | 宣言 `ratio`。公開列挙の6種に従い、672×1584は受理しない |
| 187 行 文1 | 横3種、縦2種、正方形の6種 | `character_performance/act_two`、`image_to_video/gen4_turbo` | 宣言 `ratio` |
| 189 行 文1 | 1080pまで入力の解像度を保つ | `video_to_video/aleph2` | 送信前は判定外（生成後の結果で決まる） |
| 189 行 文2 | 入力は2〜30秒、30 fps以下。許容長は時刻の整合性にも使う | `video_to_video/aleph2` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要）。規則 `_check_aleph_duration`（`test_runway_aleph_relative_keyframe_windows`） |
| 191 行 文1 | 480pまたは768p | `image_to_video/h3_max`、`text_to_video/h3_max` | 宣言 `resolution` |
| 191 行 文2 | 5〜15秒 | `image_to_video/h3_max`、`text_to_video/h3_max` | 宣言 `duration` |
| 191 行 文3 | ratio は受け付けない | `image_to_video/h3_max`、`text_to_video/h3_max` | 宣言 `additionalProperties=false` |
| 191 行 文4 | 先頭は必須で末尾は任意。各辺256 px以上で、比率は入力に従う | `image_to_video/h3_max` | 規則 `first_and_last`（`test_runway_video_rejects_documented_invalid_inputs`）。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要）。代表例は `image_to_video/gemini_omni_flash_1.1` |
| 191 行 文5 | 書き換えは disabled、balanced（既定）、quality のいずれか | `image_to_video/h3_max`、`text_to_video/h3_max` | 宣言 `promptExpansionMode` |
| 193 行 文1 | 480p、720p、1080pを選べる。既定は auto_1080p | `image_to_video/happywan`、`image_to_video/happywan_prime`、`text_to_video/happywan`、`text_to_video/happywan_prime`、`video_to_video/happywan`、`video_to_video/happywan_prime` | 宣言 `ratio` |
| 193 行 文2 | 2〜45秒、文は25,000文字まで | `image_to_video/happywan`、`image_to_video/happywan_prime`、`text_to_video/happywan`、`text_to_video/happywan_prime`、`video_to_video/happywan`、`video_to_video/happywan_prime` | 宣言 `duration,promptText` |
| 193 行 文3 | 画像50枚（各30 MB）、動画10本（主動画込み）、音声10本まで。各クリップは2〜45秒、種類ごとに計45秒以内 | `image_to_video/happywan`、`image_to_video/happywan_prime`、`text_to_video/happywan`、`text_to_video/happywan_prime`、`video_to_video/happywan`、`video_to_video/happywan_prime` | 宣言 `promptImage/references,referenceVideos,referenceAudio`。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 193 行 文4 | 先頭と末尾は片側でも両方でも可。位置なし画像や他の参照媒体との併用は禁止 | `image_to_video/happywan`、`image_to_video/happywan_prime` | 規則 `keyframes_without_other_media`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_keyframes_exclude_unpositioned_images`）。代表例は `image_to_video/happywan`、`image_to_video/happywan_prime`、`image_to_video/wan3_prime` |
| 193 行 文5 | 動画の扱いは reference（既定）、edit、extend | `video_to_video/happywan`、`video_to_video/happywan_prime` | 宣言 `mode` |
| 193 行 文6 | 編集では元の尺・構図を保ち duration 禁止。延長では構図を保ち追加参照禁止 | `video_to_video/happywan`、`video_to_video/happywan_prime` | 動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_happywan_extend_references`）。代表例は `video_to_video/happywan` |
| 193 行 文7 | 編集・延長では自動比率が必要 | `video_to_video/happywan`、`video_to_video/happywan_prime` | 動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/happywan`、`video_to_video/happywan_prime` |
| 193 行 文8 | 入力と出力を合わせて90秒以内 | `video_to_video/happywan`、`video_to_video/happywan_prime` | 送信前は判定外（実際の尺が必要） |
| 195 行 文1 | 全モードで auto_4k 可 | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `ratio` |
| 195 行 文2 | UHD 3840×2160 と DCI 4096×2160 はテキスト・参照に限定 | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `ratio`。画像入力の規則 `happywan_prime_frame_ratio`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_happywan_prime_uhd_keyframe`）。動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_video_edit_fixed_ratio`）。代表例は `image_to_video/happywan_prime`、`video_to_video/happywan_prime` |
| 195 行 文3 | キーフレームは残り5種の4K寸法か auto_4k を使える | `image_to_video/happywan_prime` | 宣言 `ratio`。画像入力の規則 `happywan_prime_frame_ratio`（`test_runway_video_rejects_documented_invalid_inputs`） |
| 195 行 文4 | 編集・延長の4K出力には auto_4k が必要 | `video_to_video/happywan_prime` | 動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_video_edit_fixed_ratio`） |
| 195 行 文5 | dynamicRange は sdr が既定。hdr は4K限定 | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `dynamicRange`。規則 `happywan_prime_hdr`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/happywan_prime` |
| 197 行 文1 | 480p、720p、1080pを選べる。既定は auto_1080p | `image_to_video/wan3`、`image_to_video/wan3_prime`、`text_to_video/wan3`、`text_to_video/wan3_prime` | 宣言 `ratio` |
| 197 行 文2 | 2〜30秒 | `image_to_video/wan3`、`image_to_video/wan3_prime`、`text_to_video/wan3`、`text_to_video/wan3_prime` | 宣言 `duration` |
| 197 行 文3 | 参照は画像10枚、動画5本、音声5本まで。動画・音声は各合計15秒未満 | `image_to_video/wan3`、`image_to_video/wan3_prime`、`text_to_video/wan3`、`text_to_video/wan3_prime` | 宣言 `promptImage/references,referenceVideos,referenceAudio`。送信前は判定外（実際の尺が必要） |
| 197 行 文4 | 先頭または両端を指定し、他の参照とは併用不可 | `image_to_video/wan3`、`image_to_video/wan3_prime` | 規則 `keyframes_without_other_media`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_keyframes_exclude_unpositioned_images`）。末尾だけの指定を明示的に禁じる文はなく、単独指定を許す。代表例は `image_to_video/happywan`、`image_to_video/happywan_prime`、`image_to_video/wan3_prime` |
| 199 行 文1 | 720p、1080p、4Kの22種。既定1280×720、480p不可 | `image_to_video/seedance2_6`、`text_to_video/seedance2_6`、`video_to_video/seedance2_6` | 宣言 `ratio` |
| 199 行 文2 | 720pは1470×630から720×1280までの6種 | `image_to_video/seedance2_6`、`text_to_video/seedance2_6`、`video_to_video/seedance2_6` | 宣言 `ratio` |
| 199 行 文3 | 1080pは2206×946から1080×1920までの6種 | `image_to_video/seedance2_6`、`text_to_video/seedance2_6`、`video_to_video/seedance2_6` | 宣言 `ratio` |
| 199 行 文4 | 4Kは4398×1886、3840×1646など10種 | `image_to_video/seedance2_6`、`text_to_video/seedance2_6`、`video_to_video/seedance2_6` | 宣言 `ratio` |
| 199 行 文5 | 4〜30秒または auto、文は15,000文字まで | `image_to_video/seedance2_6`、`text_to_video/seedance2_6`、`video_to_video/seedance2_6` | 宣言 `duration,promptText` |
| 199 行 文6 | 画像30枚、動画10本、音声10本まで。主動画は1枠を使う | `image_to_video/seedance2_6`、`text_to_video/seedance2_6`、`video_to_video/seedance2_6` | 宣言 `references,referenceVideos,referenceAudio`。位置なしの promptImage は規則 `distinct_image_modes`（`test_runway_seedance_unpositioned_image_limit`）。代表例は `image_to_video/seedance2_6` |
| 199 行 文7 | 入力・参照動画は480p以上 | `image_to_video/seedance2_6`、`text_to_video/seedance2_6`、`video_to_video/seedance2_6` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 199 行 文8 | 2.5と同じ参照・延長・編集を使える | `video_to_video/seedance2_6` | 宣言 `mode`。動画入力の規則 `seedance_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_seedance_edit_prompt`、`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/seedance2_5`、`video_to_video/seedance2_5_flash`、`video_to_video/seedance2_6` |
| 199 行 文9 | 延長・編集は ratio 禁止。入力に応じて4K、1080p、720pで出力 | `video_to_video/seedance2_6` | 動画入力の規則 `seedance_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_video_edit_fixed_ratio`）。送信前は判定外（生成後の結果で決まる）。代表例は `video_to_video/seedance2_5`、`video_to_video/seedance2_6` |
| 199 行 文10 | mp4（既定）または mov | `image_to_video/seedance2_6`、`text_to_video/seedance2_6`、`video_to_video/seedance2_6` | 宣言 `outputFormat` |
| 199 行 文11 | 下書き不可 | `image_to_video/seedance2_6`、`text_to_video/seedance2_6`、`video_to_video/seedance2_6` | 宣言 `additionalProperties=false` |
| 201 行 文1 | 480p〜4Kで24種、既定1280×720との記載 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `ratio`。実測で4398×1886を受理、宣言の28種を採用（`test_runway_seedance_25_accepts_additional_4k_ratios`） |
| 201 行 文2 | 4Kは3840×1646など6種との記載 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `ratio`。実測で4398×1886を受理、宣言の28種を採用（`test_runway_seedance_25_accepts_additional_4k_ratios`） |
| 201 行 文3 | 4〜30秒 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `duration` |
| 201 行 文4 | 480pの横長と縦長は854×480と480×854 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `ratio` |
| 201 行 文5 | 入力・参照動画は480p以上 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 201 行 文6 | reference（既定）、extend、edit を選べる | `video_to_video/seedance2_5` | 宣言 `mode` |
| 201 行 文7 | 延長・編集には文が必要で ratio 不可。編集は duration=auto が必須 | `video_to_video/seedance2_5` | 動画入力の規則 `seedance_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_seedance_edit_prompt`、`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/seedance2_5`、`video_to_video/seedance2_5_flash`、`video_to_video/seedance2_6` |
| 201 行 文8 | 延長と編集は入力が720p超なら1080p、ほかは720pになる | `video_to_video/seedance2_5` | 送信前は判定外（生成後の結果で決まる） |
| 201 行 文9 | draft=true は指定比率の480p下書き | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `draft,ratio` |
| 201 行 文10 | 成功後7日以内に draftTaskId で1080pに再生成との記載 | `text_to_video/seedance2_5` | 宣言 `draftTaskId`。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`）。送信前は判定外（既存タスクの所有者・状態・日時などが必要） |
| 201 行 文12 | mp4（既定）または高精度の mov | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `outputFormat` |
| 201 行 文13 | 下書きは MOV 不可。再生成時も outputFormat 不可との記載 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 規則 `seedance_preview_format`（`test_runway_video_rejects_documented_invalid_inputs`）。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`）。代表例は `text_to_video/seedance2_5` |
| 203 行 文1 | 480pと720pの12種、既定1280×720 | `image_to_video/seedance2_5_flash`、`text_to_video/seedance2_5_flash`、`video_to_video/seedance2_5_flash` | 宣言 `ratio` |
| 203 行 文2 | 4〜30秒、文は15,000文字まで | `image_to_video/seedance2_5_flash`、`text_to_video/seedance2_5_flash`、`video_to_video/seedance2_5_flash` | 宣言 `duration,promptText` |
| 203 行 文3 | 画像10枚、動画5本、音声5本まで。主動画は1枠を使う | `image_to_video/seedance2_5_flash`、`text_to_video/seedance2_5_flash`、`video_to_video/seedance2_5_flash` | 宣言 `references,referenceVideos,referenceAudio`。位置なしの promptImage は規則 `distinct_image_modes`（`test_runway_seedance_unpositioned_image_limit`）。代表例は `image_to_video/seedance2_5_flash` |
| 203 行 文4 | 入力・参照動画は480p以上 | `image_to_video/seedance2_5_flash`、`text_to_video/seedance2_5_flash`、`video_to_video/seedance2_5_flash` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 203 行 文5 | 2.5と同じ参照・延長・編集を使えて720pで出力 | `video_to_video/seedance2_5_flash` | 宣言 `mode`。動画入力の規則 `seedance_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_seedance_edit_prompt`、`test_runway_video_edit_fixed_ratio`）。送信前は判定外（生成後の結果で決まる）。代表例は `video_to_video/seedance2_5`、`video_to_video/seedance2_5_flash`、`video_to_video/seedance2_6` |
| 203 行 文6 | MP4（既定）または MOV | `image_to_video/seedance2_5_flash`、`text_to_video/seedance2_5_flash`、`video_to_video/seedance2_5_flash` | 宣言 `outputFormat` |
| 203 行 文7 | 下書き、1080p、4Kは不可 | `image_to_video/seedance2_5_flash`、`text_to_video/seedance2_5_flash`、`video_to_video/seedance2_5_flash` | 宣言 `ratio,additionalProperties=false` |
| 205 行 文1 | 480p〜4Kの24種 | `image_to_video/seedance2`、`text_to_video/seedance2`、`video_to_video/seedance2` | 宣言 `ratio` |
| 205 行 文2 | ビットレートは standard（既定）または high | `image_to_video/seedance2`、`text_to_video/seedance2`、`video_to_video/seedance2` | 宣言 `bitrate` |
| 207 行 文1 | 480pと720pの12種に限定 | `image_to_video/seedance2_fast`、`text_to_video/seedance2_fast`、`video_to_video/seedance2_fast` | 宣言 `ratio` |
| 207 行 文2 | ビットレートは standard（既定）または high | `image_to_video/seedance2_fast`、`text_to_video/seedance2_fast`、`video_to_video/seedance2_fast` | 宣言 `bitrate` |
| 209 行 文1 | 480pと720pの12種に限定 | `image_to_video/seedance2_mini`、`text_to_video/seedance2_mini`、`video_to_video/seedance2_mini` | 宣言 `ratio` |
| 209 行 文2 | ビットレートは standard（既定）または high | `image_to_video/seedance2_mini`、`text_to_video/seedance2_mini`、`video_to_video/seedance2_mini` | 宣言 `bitrate` |
| 211 行 文1 | adaptive を含む7比率と768P、2K（既定） | `image_to_video/hailuo3`、`text_to_video/hailuo3`、`video_to_video/hailuo3` | 宣言 `ratio,resolution` |
| 211 行 文2 | 5〜15秒 | `image_to_video/hailuo3`、`text_to_video/hailuo3`、`video_to_video/hailuo3` | 宣言 `duration` |
| 211 行 文3 | adaptive には画像または動画が必要 | `image_to_video/hailuo3`、`text_to_video/hailuo3`、`video_to_video/hailuo3` | 画像・動画入力は宣言 `promptImage`、`promptVideo` で主媒体が必須。テキスト生成の規則 `hailuo_adaptive_ratio`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/hailuo3` |
| 211 行 文4 | キーフレームと位置なし画像は排他。音声参照には位置なし画像が必要 | `image_to_video/hailuo3`、`text_to_video/hailuo3`、`video_to_video/hailuo3` | 規則 `hailuo_audio_references`（`test_runway_hailuo_audio_requires_reference_images`、`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_keyframes_exclude_unpositioned_images`）。代表例は `image_to_video/hailuo3`、`text_to_video/hailuo3` |
| 213 行 文1 | 7比率と480p（既定）、720p、1080p | `text_to_video/grok_imagine_1_5` | 宣言 `ratio,resolution` |
| 213 行 文2 | 1〜15秒 | `text_to_video/grok_imagine_1_5` | 宣言 `duration` |
| 213 行 文3 | 番号で参照できる画像7枚まで、音声3本まで。各音声3〜15秒 | `text_to_video/grok_imagine_1_5` | 宣言 `references,referenceAudio`。送信前は判定外（実際の尺が必要） |
| 213 行 文4 | 音声参照には画像が必要で、画像参照時は720pまで | `text_to_video/grok_imagine_1_5` | テキスト生成の規則 `grok_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`） |
| 215 行 文1 | 480p（既定）、720p、1080p | `image_to_video/grok_imagine_1_5` | 宣言 `resolution` |
| 215 行 文2 | 入力の比率を保つ | `image_to_video/grok_imagine_1_5` | 送信前は判定外（生成後の結果で決まる） |
| 215 行 文3 | 先頭1枚に限定 | `image_to_video/grok_imagine_1_5` | 宣言 `promptImage` |
| 217 行 文1 | 480p、720p、1080pの21種。既定848×480 | `text_to_video/grok_imagine_1_5_lite` | 宣言 `ratio` |
| 217 行 文2 | 1080pは720pから拡大する | `text_to_video/grok_imagine_1_5_lite` | 送信前は判定外（生成後の結果で決まる） |
| 217 行 文3 | 1〜15秒、既定8秒 | `text_to_video/grok_imagine_1_5_lite` | 宣言 `duration` |
| 217 行 文4 | 画像と音声の参照は不可 | `text_to_video/grok_imagine_1_5_lite` | 宣言 `additionalProperties=false` |
| 219 行 文1 | 自動比率は480p（既定）、720p、1080p。入力比率を保ち、1080pは拡大 | `image_to_video/grok_imagine_1_5_lite` | 宣言 `ratio`。送信前は判定外（生成後の結果で決まる） |
| 219 行 文2 | 先頭1枚に限定し、文は省略可 | `image_to_video/grok_imagine_1_5_lite` | 宣言 `promptImage,promptText` |
| 221 行 文1 | 3〜60秒（既定5秒）、480p〜2K（既定720p）。音声は既定で有効、任意の seed は0〜2147483647 | `image_to_video/pixverse_v7`、`text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 宣言 `duration,resolution,audio,seed` |
| 221 行 文2 | UTF-8 で2,048バイト以内。参照は @ と種類・番号またはタグで指定 | `image_to_video/pixverse_v7`、`text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 規則 `pixverse_prompt_length`（`test_runway_video_rejects_documented_invalid_inputs`）。送信前は判定外（自由記述の指示で構文の指定がない）。代表例は `text_to_video/pixverse_v7` |
| 221 行 文3 | 視覚参照なしでは8比率、既定16対9。auto は不可 | `text_to_video/pixverse_v7` | 宣言 `ratio`。規則 `pixverse_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`） |
| 221 行 文4 | 視覚参照ありなら auto が既定で8比率も可 | `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 宣言 `ratio`。規則 `pixverse_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/pixverse_v7` |
| 221 行 文5 | 先頭1枚を URI か配列で指定。文は任意、ratio と参照は不可 | `image_to_video/pixverse_v7` | 宣言 `promptImage,promptText,additionalProperties=false` |
| 221 行 文6 | 画像30枚、MP4/MOV 5本（主動画込み）、MP3/M4A/WAV 5本まで。音声に視覚参照が必要。画像は2048 pxまでに縮小、動画は32/47 MB、音声は15 MB、各3〜30秒で種類別に計30秒まで | `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 宣言 `references,referenceVideos,referenceAudio`。規則 `pixverse_text_formats`、`pixverse_edit_formats`（`test_runway_video_enforces_model_specific_input_formats`、`test_runway_pixverse_edit_formats`）。規則 `pixverse_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`）。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要）。代表例は `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` |
| 223 行 文1 | 3〜45秒（既定5秒）か auto（判定不能なら30秒）。音声付きで動画入力は不可 | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 宣言 `duration,model` |
| 223 行 文2 | 480pと1080pの12種と自動2種、既定1920×1080。自動判定不能時は16対9 | `text_to_video/kling_4_5` | 宣言 `ratio` |
| 223 行 文3 | auto_480p と auto_1080p（既定）で画像比率を保つ | `image_to_video/kling_4_5` | 宣言 `ratio` |
| 223 行 文4 | 先頭の単一 URI または先頭・末尾の1〜2枚。片側も可 | `image_to_video/kling_4_5` | 宣言 `promptImage`。画像の末尾指定で文がなければ実測400。規則 `kling45_last_frame`（`test_runway_kling_45_requires_prompt_for_last_frame`） |
| 223 行 文5 | JPG/JPEG/PNG、各辺300 px以上、比率0.4〜2.5、30 MB以下 | `image_to_video/kling_4_5` | 規則 `kling45_frame_formats`（`test_runway_video_enforces_model_specific_input_formats`、`test_runway_kling_single_frame_format`）。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 223 行 文6 | 英語52,000文字・非英語22,000文字で混在時も枠を共有。画像入力で文は任意との記載 | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 宣言 `promptText`。規則 `kling_prompt_length`（`test_runway_kling_non_english_prompt_limit`）。画像の末尾指定で文がなければ実測400。規則 `kling45_last_frame`（`test_runway_kling_45_requires_prompt_for_last_frame`）。送信前は判定外（資料に混在時の換算式がない）。代表例は `image_to_video/kling_4_5`、`text_to_video/kling_4_5` |
| 223 行 文7 | draft=true か480pで下書き。成功後14日以内にテキスト生成先へ model と draftTaskId のみを送り1080p化 | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 宣言 `draft,ratio`。テキスト生成先での再生成の規則 `kling45_draft`（`test_runway_video_rejects_documented_invalid_inputs`）。送信前は判定外（既存タスクの所有者・状態・日時などが必要）。代表例は `text_to_video/kling_4_5` |
| 225 行 文1 | 3〜20秒（既定5秒）、720pで音声付き | `image_to_video/kling_4_flash`、`text_to_video/kling_4_flash`、`video_to_video/kling_4_flash` | 宣言 `duration,ratio` |
| 225 行 文2 | 1280×720（既定）、720×1280、960×960、1464×628、自動720p | `text_to_video/kling_4_flash` | 宣言 `ratio` |
| 225 行 文3 | 940×940と1460×624も別名で受理 | `text_to_video/kling_4_flash` | 宣言 `ratio` |
| 225 行 文4 | 先頭1枚のみ、ratio は省略または auto_720p | `image_to_video/kling_4_flash` | 宣言 `promptImage,ratio` |
| 225 行 文5 | 長さとテキスト生成と同じ比率を指定可。既定は auto_720p | `video_to_video/kling_4_flash` | 宣言 `duration,ratio` |
| 225 行 文6 | 先頭込みで画像10枚、主動画込みで動画5本、合計20秒まで | `image_to_video/kling_4_flash`、`text_to_video/kling_4_flash`、`video_to_video/kling_4_flash` | 宣言 `references,referenceVideos`。規則 `kling_flash_image_count`、`kling_flash_video_count`（`test_runway_kling_flash_image_total`、`test_runway_video_rejects_documented_invalid_inputs`）。送信前は判定外（実際の尺が必要）。代表例は `image_to_video/kling_4_flash`、`video_to_video/kling_4_flash` |
| 225 行 文7 | 入力動画は3〜21秒。20秒超は切り詰める | `image_to_video/kling_4_flash`、`text_to_video/kling_4_flash`、`video_to_video/kling_4_flash` | 送信前は判定外（実際の尺が必要） |
| 225 行 文8 | 先頭画像と動画の比率は0.4〜2.5 | `image_to_video/kling_4_flash`、`text_to_video/kling_4_flash`、`video_to_video/kling_4_flash` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 225 行 文9 | 画像は各辺300 px以上、動画は各辺700 px以上、24〜60 fps | `image_to_video/kling_4_flash`、`text_to_video/kling_4_flash`、`video_to_video/kling_4_flash` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 225 行 文10 | 英語26,000文字・非英語11,000文字を共有。画像入力で参照なしの場合だけ文を省略可 | `image_to_video/kling_4_flash`、`text_to_video/kling_4_flash`、`video_to_video/kling_4_flash` | 宣言 `promptText`。規則 `kling_prompt_length`（`test_runway_kling_non_english_prompt_limit`）。画像入力の規則 `kling_image_prompt`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_kling_video_reference_prompt`）。送信前は判定外（資料に混在時の換算式がない）。代表例は `image_to_video/kling_4`、`image_to_video/kling_4_flash`、`text_to_video/kling_4_flash` |
| 227 行 文1 | 3〜30秒（既定5秒）、720p（既定）・1080pとの記載 | `image_to_video/kling_4`、`text_to_video/kling_4`、`video_to_video/kling_4` | 宣言 `duration,ratio`。実測で4K HDR も受理（`test_runway_kling_4_accepts_4k_hdr`） |
| 227 行 文2 | 720pと1080pの寸法各4種 | `text_to_video/kling_4` | 宣言 `ratio`。実測で4K HDR も受理（`test_runway_kling_4_accepts_4k_hdr`） |
| 227 行 文3 | 自動の720pまたは1080p | `text_to_video/kling_4` | 宣言 `ratio`。実測で4K HDR も受理（`test_runway_kling_4_accepts_4k_hdr`） |
| 227 行 文4 | 既定では横長720p | `text_to_video/kling_4` | 送信前は判定外（省略した値を Runway が決める） |
| 227 行 文5 | 自動比率で入力の構図を保ちながら品質を指定 | `image_to_video/kling_4`、`video_to_video/kling_4` | 宣言 `ratio` |
| 227 行 文6 | 単一画像または先頭1枚、中間8枚までを順に、末尾1枚まで | `image_to_video/kling_4` | 宣言 `promptImage`。規則 `kling4_frames`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_duplicate_frame_positions`） |
| 227 行 文7 | 参照画像とフレームは合計10枚まで | `image_to_video/kling_4`、`text_to_video/kling_4`、`video_to_video/kling_4` | 宣言 `references`。フレームとの合算は画像入力・動画入力に適用。規則 `kling4_frames`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/kling_4` |
| 227 行 文8 | 参照動画は5本まで。各3〜31秒、24〜60 fps、各辺700 px以上、比率0.4〜2.5、合計30秒までで長尺は切り詰める | `image_to_video/kling_4`、`text_to_video/kling_4`、`video_to_video/kling_4` | 宣言 `referenceVideos`。動画入力は主動画とは別に4本まで。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 227 行 文9 | 元動画の尺と構図を引き継ぎ duration 不可との記載。画像は10枚まで | `video_to_video/kling_4` | 宣言 `references`。実測で3秒指定を受理（`test_runway_kling_4_edit_accepts_duration`） |
| 227 行 文10 | フレーム・参照画像は各辺300 px以上 | `image_to_video/kling_4`、`text_to_video/kling_4`、`video_to_video/kling_4` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 227 行 文11 | 英語26,000文字・非英語11,000文字を混在時も共有 | `image_to_video/kling_4`、`text_to_video/kling_4`、`video_to_video/kling_4` | 宣言 `promptText`。規則 `kling_prompt_length`（`test_runway_kling_non_english_prompt_limit`）。送信前は判定外（資料に混在時の換算式がない）。代表例は `text_to_video/kling_4` |
| 227 行 文12 | 画像入力でフレームだけのときを除き文が必要 | `image_to_video/kling_4`、`text_to_video/kling_4`、`video_to_video/kling_4` | 宣言 `promptText`。画像入力の規則 `kling_image_prompt`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_kling_video_reference_prompt`）。代表例は `image_to_video/kling_4`、`image_to_video/kling_4_flash` |
| 229 行 文1 | 1920×1080（既定）、1440×1440、1080×1920 | `text_to_video/kling2.5_turbo_pro` | 宣言 `ratio` |
| 229 行 文2 | 1280×720、720×720、720×1280も可 | `text_to_video/kling2.5_turbo_pro` | 宣言 `ratio` |
| 229 行 文3 | 5秒（既定）か10秒 | `image_to_video/kling2.5_turbo_pro`、`text_to_video/kling2.5_turbo_pro` | 宣言 `duration` |
| 229 行 文4 | 先頭を必須、末尾を任意とし比率は画像に従う | `image_to_video/kling2.5_turbo_pro` | 規則 `first_and_last`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/gemini_omni_flash_1.1` |
| 229 行 文5 | cfgScale は0〜1、既定0.5 | `image_to_video/kling2.5_turbo_pro`、`text_to_video/kling2.5_turbo_pro` | 宣言 `cfgScale` |
| 229 行 文6 | 画像は各辺300 px以上 | `image_to_video/kling2.5_turbo_pro` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 231 行 文1 | 3〜15秒、既定5秒 | `image_to_video/kling3.0_4k`、`image_to_video/kling3.0_pro`、`image_to_video/kling3.0_standard`、`text_to_video/kling3.0_4k`、`text_to_video/kling3.0_pro`、`text_to_video/kling3.0_standard` | 宣言 `duration` |
| 231 行 文2 | Standard、Pro、4Kでそれぞれ横長・縦長・正方形の3種 | `text_to_video/kling3.0_4k`、`text_to_video/kling3.0_pro`、`text_to_video/kling3.0_standard` | 宣言 `ratio` |
| 231 行 文3 | 先頭を必須、末尾と ratio を任意とし、両端指定時は先頭の比率 | `image_to_video/kling3.0_4k`、`image_to_video/kling3.0_pro`、`image_to_video/kling3.0_standard` | 宣言 `ratio`。規則 `first_and_last`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/gemini_omni_flash_1.1` |
| 231 行 文4 | 音声は既定で有効 | `image_to_video/kling3.0_4k`、`image_to_video/kling3.0_pro`、`image_to_video/kling3.0_standard`、`text_to_video/kling3.0_4k`、`text_to_video/kling3.0_pro`、`text_to_video/kling3.0_standard` | 宣言 `audio` |
| 231 行 文5 | cfgScale は0〜1、既定0.5 | `image_to_video/kling3.0_4k`、`image_to_video/kling3.0_pro`、`image_to_video/kling3.0_standard`、`text_to_video/kling3.0_4k`、`text_to_video/kling3.0_pro`、`text_to_video/kling3.0_standard` | 宣言 `cfgScale` |
| 231 行 文6 | 最大6区間、文は各3〜512文字、合計3〜15秒 | `image_to_video/kling3.0_4k`、`image_to_video/kling3.0_pro`、`image_to_video/kling3.0_standard`、`text_to_video/kling3.0_4k`、`text_to_video/kling3.0_pro`、`text_to_video/kling3.0_standard` | 宣言 `providerSettings.multiPrompt,MultiPrompt.prompt`。規則 `kling_multishot`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/kling3.0_pro` |
| 231 行 文7 | intelligence は promptText 必須 | `image_to_video/kling3.0_4k`、`image_to_video/kling3.0_pro`、`image_to_video/kling3.0_standard`、`text_to_video/kling3.0_4k`、`text_to_video/kling3.0_pro`、`text_to_video/kling3.0_standard` | 規則 `kling_multishot`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/kling3.0_pro` |
| 231 行 文8 | 画像は各辺300 px以上 | `image_to_video/kling3.0_4k`、`image_to_video/kling3.0_pro`、`image_to_video/kling3.0_standard` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 233 行 文1 | 長さ、比率と音声の既定は Kling 3.0 と共通 | `image_to_video/klingO3_4k`、`image_to_video/klingO3_pro`、`image_to_video/klingO3_standard`、`text_to_video/klingO3_4k`、`text_to_video/klingO3_pro`、`text_to_video/klingO3_standard` | 宣言 `duration,ratio,audio` |
| 233 行 文2 | フレーム込みで7枚まで | `image_to_video/klingO3_4k`、`image_to_video/klingO3_pro`、`image_to_video/klingO3_standard` | 規則 `kling_o3_references`（`test_runway_kling_o3_counts_frames_with_reference_images`、`test_runway_kling_o3_accepts_single_reference_image`）。代表例は `image_to_video/klingO3_standard` |
| 233 行 文3 | 末尾と multiPrompt は排他 | `image_to_video/klingO3_4k`、`image_to_video/klingO3_pro`、`image_to_video/klingO3_standard` | 規則 `kling_o3_last_frame`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_kling_o3_last_reference`）。代表例は `image_to_video/klingO3_pro` |
| 233 行 文4 | 動画は10秒まで、各辺720〜3840 px。参照画像は4枚まで | `video_to_video/klingO3_4k`、`video_to_video/klingO3_pro`、`video_to_video/klingO3_standard` | 規則 `kling_o3_references`（`test_runway_kling_o3_edit_reference_limit`、`test_runway_kling_o3_accepts_single_reference_image`）。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要）。代表例は `video_to_video/klingO3_standard` |
| 233 行 文5 | keepOriginalSound は既定で有効 | `video_to_video/klingO3_4k`、`video_to_video/klingO3_pro`、`video_to_video/klingO3_standard` | 宣言 `providerSettings.keepOriginalSound` |
| 233 行 文6 | multiPrompt はテキスト・画像入力で使用可能 | `image_to_video/klingO3_4k`、`image_to_video/klingO3_pro`、`image_to_video/klingO3_standard`、`text_to_video/klingO3_4k`、`text_to_video/klingO3_pro`、`text_to_video/klingO3_standard`、`video_to_video/klingO3_4k`、`video_to_video/klingO3_pro`、`video_to_video/klingO3_standard` | テキストと画像の生成に適用。規則 `kling_multishot`（`test_runway_video_rejects_documented_invalid_inputs`）。動画編集は実測で400。規則 `kling_o3_edit_settings`（`test_runway_kling_o3_edits_reject_multi_prompt`）。代表例は `text_to_video/kling3.0_pro`、`video_to_video/klingO3_standard` |
| 235 行 文1 | 720pと1080pで10比率 | `text_to_video/happyhorse_1_0` | 宣言 `ratio` |
| 237 行 文1 | 720P（既定）または1080P | `image_to_video/happyhorse_1_0` | 宣言 `resolution` |
| 237 行 文2 | 出力は入力と同じ比率 | `image_to_video/happyhorse_1_0` | 送信前は判定外（生成後の結果で決まる） |
| 237 行 文3 | 画像は各辺300 px以上 | `image_to_video/happyhorse_1_0` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 239 行 文1 | 文は4,000文字まで、3〜15秒または auto（既定） | `image_to_video/gemini_omni_flash_1.2`、`text_to_video/gemini_omni_flash_1.2`、`video_to_video/gemini_omni_flash_1.2` | 宣言 `promptText,duration` |
| 239 行 文2 | 360p〜4Kの縦横8種、既定1280×720 | `image_to_video/gemini_omni_flash_1.2`、`text_to_video/gemini_omni_flash_1.2` | 宣言 `ratio` |
| 239 行 文3 | 画像5枚、動画3本までで各10秒以下 | `text_to_video/gemini_omni_flash_1.2` | 宣言 `references,referenceVideos`。送信前は判定外（実際の尺が必要） |
| 239 行 文4 | 先頭は必須、末尾は任意で他の参照は禁止 | `image_to_video/gemini_omni_flash_1.2` | 宣言 `promptImage,additionalProperties=false`。規則 `first_and_last`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/gemini_omni_flash_1.1` |
| 239 行 文5 | 元動画1本。参照は10秒以下・画像5枚、延長は30秒以下・画像なし、編集は10秒未満・画像5枚・duration=auto | `video_to_video/gemini_omni_flash_1.2` | 宣言 `videoUri,mode,references`。規則 `gemini_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。送信前は判定外（実際の尺が必要） |
| 239 行 文6 | 参照時は ratio、編集と延長は resolution（360p〜4K、既定720p）を使い ratio なし | `video_to_video/gemini_omni_flash_1.2` | 宣言 `resolution,ratio`。規則 `gemini_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_video_edit_fixed_ratio`） |
| 239 行 文7 | 画像と動画を合わせて64 MiB以内 | `image_to_video/gemini_omni_flash_1.2`、`text_to_video/gemini_omni_flash_1.2`、`video_to_video/gemini_omni_flash_1.2` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 241 行 文1 | 1280×720（既定）と720×1280に限定 | `image_to_video/gemini_omni_flash`、`text_to_video/gemini_omni_flash` | 宣言 `ratio` |
| 243 行 文1 | ratio は使わず720pで向きは入力に従う | `video_to_video/gemini_omni_flash` | 宣言 `additionalProperties=false` |
| 243 行 文2 | 入力は10秒まで | `video_to_video/gemini_omni_flash` | 送信前は判定外（実際の尺が必要） |
| 245 行 文1 | 入力は30秒まで | `video_upscale/magnific_video_upscaler_creative` | 送信前は判定外（実際の尺が必要） |
| 245 行 文2 | 720p、1k、2k（既定）、4k | `video_upscale/magnific_video_upscaler_creative` | 宣言 `resolution` |
| 245 行 文3 | video_upscale に指定の model 名を送る | `video_upscale/magnific_video_upscaler_creative` | 宣言 `model` |
| 247 行 文1 | 入力は300秒まで | `video_upscale/enhance_frame_rate` | 送信前は判定外（実際の尺が必要） |
| 247 行 文2 | targetFramerate は必須。整数7種と23_98、29_97、59_94 | `video_upscale/enhance_frame_rate` | 宣言 `targetFramerate` |
| 247 行 文3 | video_upscale に指定の model 名を送る | `video_upscale/enhance_frame_rate` | 宣言 `model` |
| 249 行 文1 | 動画1本を入力して音声のみを返す | `video_to_audio/mirelo_sfx_2_1`、`video_to_audio/mirelo_sfx_2_0` | 送信前は判定外（音声生成で対象7経路の外） |
| 249 行 文2 | 入力は600秒まで | `video_to_audio/mirelo_sfx_2_1`、`video_to_audio/mirelo_sfx_2_0` | 送信前は判定外（音声生成で対象7経路の外） |
| 249 行 文3 | duration は必須で1〜600秒かつ入力の尺以下 | `video_to_audio/mirelo_sfx_2_1`、`video_to_audio/mirelo_sfx_2_0` | 送信前は判定外（音声生成で対象7経路の外） |
| 251 行 文1 | 指定比率と異なる入力は中央で切り抜く | `ratio` 欄のある全82組 | 送信前は判定外（生成後の結果で決まる） |
| 253 行 文1 | 他社モデルでは切り抜きや拡縮の方式が異なる場合がある | 253 行に掲載された対象の全54組 | 送信前は判定外（生成後の結果で決まる） |

## モデルガイドの動画モデル

| 位置 | 制約の要旨 | モデル ID | 扱い |
| --- | --- | --- | --- |
| 16 行 文1 | 60秒まで、480p〜2K、音声切替、先頭入力、画像30枚・動画5本・音声5本まで | `image_to_video/pixverse_v7`、`text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 宣言 `duration,resolution,audio,promptImage,references,referenceVideos,referenceAudio` |
| 17 行 文1 | 3〜45秒、音声付き1080p、テキストまたは両端画像、480p下書きと1080p再生成 | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 宣言 `duration,ratio,promptImage,draft,draftTaskId` |
| 18 行 文1 | 720pで3〜20秒、文、先頭画像、画像・動画参照、動画編集 | `image_to_video/kling_4_flash`、`text_to_video/kling_4_flash`、`video_to_video/kling_4_flash` | 宣言 `duration,ratio,promptImage,references,referenceVideos,videoUri` |
| 23 行 文1 | 360p〜4Kで文、画像、参照、編集、延長に対応 | `image_to_video/gemini_omni_flash_1.2`、`text_to_video/gemini_omni_flash_1.2`、`video_to_video/gemini_omni_flash_1.2` | 宣言 `ratio,resolution,mode` |
| 24 行 文1 | 720p・1080pで3〜30秒、文・画像・映像参照と編集 | `image_to_video/kling_4`、`text_to_video/kling_4`、`video_to_video/kling_4` | 宣言 `ratio,duration`。実測で4K HDR も受理（`test_runway_kling_4_accepts_4k_hdr`） |
| 25 行 文1 | 最大30秒、720p・1080p・4Kで音声付き、画像・動画・音声参照 | `image_to_video/seedance2_6`、`text_to_video/seedance2_6`、`video_to_video/seedance2_6` | 宣言 `duration,ratio,audio,references,referenceVideos,referenceAudio` |
| 26 行 文1 | 最大30秒、480p〜4K、画像・動画・音声参照 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `duration,ratio,references,referenceVideos,referenceAudio` |
| 27 行 文1 | 最大30秒、480pか720p、画像・動画・音声参照 | `image_to_video/seedance2_5_flash`、`text_to_video/seedance2_5_flash`、`video_to_video/seedance2_5_flash` | 宣言 `duration,ratio,references,referenceVideos,referenceAudio` |
| 28 行 文1 | 長さ、比率、音声を設定できる | `image_to_video/seedance2`、`text_to_video/seedance2`、`video_to_video/seedance2` | 宣言 `duration,ratio,audio` |
| 29 行 文1 | 480pと720pで長さ、比率、参照、音声を指定可 | `image_to_video/seedance2_fast`、`text_to_video/seedance2_fast`、`video_to_video/seedance2_fast` | 宣言 `duration,ratio,references,audio` |
| 30 行 文1 | 480pと720pで長さ、比率、参照、音声を指定可 | `image_to_video/seedance2_mini`、`text_to_video/seedance2_mini`、`video_to_video/seedance2_mini` | 宣言 `duration,ratio,references,audio` |
| 31 行 文1 | キーフレームで編集を指定できる | `video_to_video/aleph2` | 宣言 `keyframes` |
| 32 行 文1 | テキストと画像から動画を生成できる | `image_to_video/gen4.5`、`text_to_video/gen4.5` | 宣言 `model` |
| 33 行 文1 | 画像から動画を生成できる | `image_to_video/gen4_turbo` | 宣言 `promptImage` |
| 34 行 文1 | 1080p、3〜15秒、任意の音声と複数ショット | `image_to_video/kling3.0_pro`、`text_to_video/kling3.0_pro` | 宣言 `ratio,duration,audio,providerSettings.multiPrompt` |
| 35 行 文1 | 1080p、画像参照、任意の音声と複数ショットに対応 | `image_to_video/klingO3_pro`、`text_to_video/klingO3_pro`、`video_to_video/klingO3_pro` | 宣言 `ratio,references,audio,providerSettings.multiPrompt`。動画編集は実測で400。規則 `kling_o3_edit_settings`（`test_runway_kling_o3_edits_reject_multi_prompt`）。代表例は `video_to_video/klingO3_pro` |
| 36 行 文1 | 画像、動画、音声を参照できる | `image_to_video/hailuo3`、`text_to_video/hailuo3`、`video_to_video/hailuo3` | 宣言 `references,referenceVideos,referenceAudio` |
| 37 行 文1 | 先頭・末尾と音声、480pと768pに対応 | `image_to_video/h3_max`、`text_to_video/h3_max` | 宣言 `resolution,promptImage` |
| 38 行 文1 | 音声、2〜45秒、キーフレーム、画像・動画・音声参照、編集・延長、480p〜1080p | `image_to_video/happywan`、`text_to_video/happywan`、`video_to_video/happywan` | 宣言 `audio,duration,promptImage,mode,ratio` |
| 39 行 文1 | 音声、2〜45秒、キーフレーム、画像・動画・音声参照と編集・延長 | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `audio,duration,promptImage,mode` |
| 39 行 文2 | 480p〜1080pと4K（SDR/HDR）に対応 | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `ratio,dynamicRange`。規則 `happywan_prime_hdr`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/happywan_prime` |
| 40 行 文1 | 音声付き、2〜30秒、画像・動画・音声参照、480p〜1080p | `image_to_video/wan3`、`text_to_video/wan3` | 宣言 `audio,duration,references,referenceVideos,referenceAudio,ratio` |
| 41 行 文1 | 音声付き、2〜30秒、画像・動画・音声参照、480p〜1080p | `image_to_video/wan3_prime`、`text_to_video/wan3_prime` | 宣言 `audio,duration,references,referenceVideos,referenceAudio,ratio` |
| 42 行 文1 | 音声付きで画像と音声を参照できる | `image_to_video/grok_imagine_1_5`、`text_to_video/grok_imagine_1_5` | 宣言 `references,referenceAudio`。テキスト生成の規則 `grok_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/grok_imagine_1_5` |
| 43 行 文1 | 文または先頭画像から480p〜1080pの動画を作る | `image_to_video/grok_imagine_1_5_lite`、`text_to_video/grok_imagine_1_5_lite` | 宣言 `ratio,promptImage` |
| 44 行 文1 | 音声付き、3〜15秒、10比率 | `image_to_video/happyhorse_1_0`、`text_to_video/happyhorse_1_0` | 宣言 `duration,ratio,resolution` |
| 45 行 文1 | 音声付きの映像を生成できる | `image_to_video/veo3.1`、`text_to_video/veo3.1` | 宣言 `audio` |
| 46 行 文1 | 音声付きの映像を生成できる | `image_to_video/veo3.1_fast`、`text_to_video/veo3.1_fast` | 宣言 `audio` |
| 47 行 文1 | 音声付きで生成する | `image_to_video/gemini_omni_flash_1.1`、`text_to_video/gemini_omni_flash_1.1`、`video_to_video/gemini_omni_flash_1.1` | 送信前は判定外（生成後の結果で決まる） |
| 48 行 文1 | 文・画像からの生成と動画編集に対応 | `image_to_video/gemini_omni_flash`、`text_to_video/gemini_omni_flash`、`video_to_video/gemini_omni_flash` | 宣言 `model` |
| 49 行 文1 | 人物の動作を映像から取り込む | `character_performance/act_two` | 宣言 `reference` |
| 50 行 文1 | 720p、3〜15秒、任意の音声と複数ショット | `image_to_video/kling3.0_standard`、`text_to_video/kling3.0_standard` | 宣言 `ratio,duration,audio,providerSettings.multiPrompt` |
| 51 行 文1 | 4K、3〜15秒、任意の音声と複数ショット | `image_to_video/kling3.0_4k`、`text_to_video/kling3.0_4k` | 宣言 `ratio,duration,audio,providerSettings.multiPrompt` |
| 52 行 文1 | 720p、画像参照、任意の音声と複数ショットに対応 | `image_to_video/klingO3_standard`、`text_to_video/klingO3_standard`、`video_to_video/klingO3_standard` | 宣言 `ratio,references,audio,providerSettings.multiPrompt`。動画編集は実測で400。規則 `kling_o3_edit_settings`（`test_runway_kling_o3_edits_reject_multi_prompt`）。代表例は `video_to_video/klingO3_standard` |
| 53 行 文1 | 4K、画像参照、任意の音声と複数ショットに対応 | `image_to_video/klingO3_4k`、`text_to_video/klingO3_4k`、`video_to_video/klingO3_4k` | 宣言 `ratio,references,audio,providerSettings.multiPrompt`。動画編集は実測で400。規則 `kling_o3_edit_settings`（`test_runway_kling_o3_edits_reject_multi_prompt`）。代表例は `video_to_video/klingO3_4k` |
| 54 行 文1 | 5秒と10秒、末尾は任意 | `image_to_video/kling2.5_turbo_pro`、`text_to_video/kling2.5_turbo_pro` | 宣言 `duration,promptImage`。規則 `first_and_last`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/gemini_omni_flash_1.1` |
| 82 行 文1 | 台本または音声ファイルから発話動画を生成する | `avatar_videos/gwm1_avatars` | 宣言 `speech` |
| 84 行 文1 | 最大4Kまで拡大 | `video_upscale/magnific_video_upscaler_creative` | 宣言 `resolution` |
| 85 行 文1 | フレームレートを変換 | `video_upscale/enhance_frame_rate` | 宣言 `targetFramerate` |
| 86 行 文1 | SDRをHDRに変換しHEVC、ProRes、EXRで出力 | `video_to_hdr/ruby` | 宣言 `outputFormat`。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 106 行 文1 | 3〜60秒（既定5秒）。480p、720p（既定）、1080p、2k | `image_to_video/pixverse_v7`、`text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 宣言 `duration,resolution` |
| 106 行 文2 | 音声は既定で有効、無効にできる | `image_to_video/pixverse_v7`、`text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 宣言 `audio` |
| 106 行 文3 | seed は任意で0〜2147483647の整数 | `image_to_video/pixverse_v7`、`text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 宣言 `seed` |
| 110 行 文1 | 文は必須で2,048バイトまで。8比率と視覚参照時の auto。画像30枚、動画5本、音声5本まで | `text_to_video/pixverse_v7` | 宣言 `promptText,ratio,references,referenceVideos,referenceAudio`。規則 `pixverse_prompt_length`（`test_runway_video_rejects_documented_invalid_inputs`）。規則 `pixverse_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`） |
| 111 行 文1 | 先頭1枚を URI か配列で指定。文は任意で2,048バイトまで。ratio と参照は不可 | `image_to_video/pixverse_v7` | 宣言 `promptImage,promptText,additionalProperties=false`。規則 `pixverse_prompt_length`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/pixverse_v7` |
| 112 行 文1 | 文は必須で2,048バイトまで。auto と8比率。主動画以外に動画4本、画像30枚、音声5本まで | `video_to_video/pixverse_v7` | 宣言 `promptText,promptVideo,ratio,references,referenceVideos,referenceAudio`。規則 `pixverse_prompt_length`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/pixverse_v7` |
| 114 行 文1 | 画像・動画参照なしの場合は auto 禁止 | `text_to_video/pixverse_v7` | 規則 `pixverse_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`） |
| 114 行 文2 | 参照画像、参照動画、参照音声はどれも併用不可 | `image_to_video/pixverse_v7` | 宣言 `additionalProperties=false` |
| 118 行 文1 | 画像は URI と任意の一意なタグを持つオブジェクトで30枚まで | `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 宣言 `references,ReferenceImage.tag`。規則 `pixverse_image_tags`（`test_runway_pixverse_unique_image_tags`）。代表例は `text_to_video/pixverse_v7` |
| 118 行 文2 | @Image1 のような番号または @ とタグで指定する | `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| 118 行 文3 | 2048 pxを超える画像は2048四方に収まるよう縮小する | `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 送信前は判定外（生成後の結果で決まる） |
| 119 行 文1 | MP4/MOV の参照はテキスト生成5本、動画入力では主動画を別に4本まで | `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 宣言 `referenceVideos`。規則 `pixverse_text_formats`、`pixverse_edit_formats`（`test_runway_video_enforces_model_specific_input_formats`、`test_runway_pixverse_edit_formats`）。代表例は `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` |
| 119 行 文2 | 各3〜30秒、HTTPS 32 MB、アップロード47 MB、合計30秒まで | `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| 119 行 文3 | @Video1 などで参照する | `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| 120 行 文1 | MP3/M4A/WAV 5本、各3〜30秒・15 MBまで、合計30秒まで | `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 宣言 `referenceAudio`。規則 `pixverse_text_formats`、`pixverse_edit_formats`（`test_runway_video_enforces_model_specific_input_formats`、`test_runway_pixverse_edit_formats`）。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要）。代表例は `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` |
| 120 行 文2 | 画像か動画の参照が必要 | `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 規則 `pixverse_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/pixverse_v7` |
| 120 行 文3 | @Audio1 などで参照する | `text_to_video/pixverse_v7`、`video_to_video/pixverse_v7` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| 147 行 文1 | 複数ショットの順序・時間・切り替えは文に記す | `image_to_video/kling_4`、`text_to_video/kling_4`、`video_to_video/kling_4` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| 147 行 文2 | duration に全体の長さを指定し、文中の区間でその長さを覆う | `image_to_video/kling_4`、`text_to_video/kling_4`、`video_to_video/kling_4` | 宣言 `duration`。送信前は判定外（自由記述の指示で構文の指定がない） |
| 180 行 文1 | 指示の時間はフレーム精度を保証しない | `image_to_video/kling_4`、`text_to_video/kling_4`、`video_to_video/kling_4` | 送信前は判定外（生成後の結果で決まる） |
| 186 行 文1 | 3〜45秒（既定5秒）か auto（推定不能なら30秒）。テキスト・画像から音声付き動画を生成 | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 宣言 `duration,model` |
| 186 行 文2 | 動画からの生成には非対応 | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 宣言 `model` |
| 186 行 文3 | 音声は常に有効 | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 宣言 `additionalProperties=false`。送信前は判定外（生成後の結果で決まる） |
| 188 行 文1 | 英語52,000文字、非英語22,000文字まで | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 宣言 `promptText`。規則 `kling_prompt_length`（`test_runway_kling_non_english_prompt_limit`）。代表例は `text_to_video/kling_4_5` |
| 188 行 文2 | 混在時も上限を共有する | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 規則 `kling_prompt_length`（`test_runway_kling_non_english_prompt_limit`）。送信前は判定外（資料に混在時の換算式がない）。代表例は `text_to_video/kling_4_5` |
| 190 行 文1 | 480p・1080pの12種（既定1920×1080）と自動2種。推定不能なら16対9 | `text_to_video/kling_4_5` | 宣言 `ratio` |
| 194 行 文1 | 21対9は992×432と2206×946 | `text_to_video/kling_4_5` | 宣言 `ratio` |
| 195 行 文1 | 16対9は854×480と1920×1080 | `text_to_video/kling_4_5` | 宣言 `ratio` |
| 196 行 文1 | 4対3は752×560と1664×1248 | `text_to_video/kling_4_5` | 宣言 `ratio` |
| 197 行 文1 | 1対1は640×640と1440×1440 | `text_to_video/kling_4_5` | 宣言 `ratio` |
| 198 行 文1 | 3対4は560×752と1248×1664 | `text_to_video/kling_4_5` | 宣言 `ratio` |
| 199 行 文1 | 9対16は480×854と1080×1920 | `text_to_video/kling_4_5` | 宣言 `ratio` |
| 201 行 文1 | 先頭の単一 URI または先頭・末尾を指定した1〜2枚の配列 | `image_to_video/kling_4_5` | 宣言 `promptImage`。画像の末尾指定で文がなければ実測400。規則 `kling45_last_frame`（`test_runway_kling_45_requires_prompt_for_last_frame`） |
| 201 行 文2 | 片側だけでもよく文は任意との記載 | `image_to_video/kling_4_5` | 画像の末尾指定で文がなければ実測400。規則 `kling45_last_frame`（`test_runway_kling_45_requires_prompt_for_last_frame`） |
| 201 行 文3 | auto_1080p（既定）か auto_480p で画像比率を保持 | `image_to_video/kling_4_5` | 宣言 `ratio` |
| 205 行 文1 | 480p下書きを1080pに再生成できる | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 宣言 `draft,draftTaskId` |
| 205 行 文2 | draft=true か480pの比率を指定する | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 宣言 `draft,ratio` |
| 205 行 文3 | draft=true なら1080p比率でも同じ比率の480pになる | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 宣言 `draft,ratio`。送信前は判定外（生成後の結果で決まる） |
| 217 行 文1 | 成功したタスクの ID を再生成に使う | `image_to_video/kling_4_5`、`text_to_video/kling_4_5` | 送信前は判定外（既存タスクの所有者・状態・日時などが必要） |
| 221 行 文1 | 画像由来の下書きもテキスト生成先で再生成する | `text_to_video/kling_4_5` | 宣言 `draftTaskId` |
| 221 行 文2 | model と draftTaskId のみを渡す | `text_to_video/kling_4_5` | テキスト生成先での再生成の規則 `kling45_draft`（`test_runway_video_rejects_documented_invalid_inputs`） |
| 221 行 文3 | draftTaskId と promptText、ratio、duration、draft=true の併用は禁止 | `text_to_video/kling_4_5` | テキスト生成先での再生成の規則 `kling45_draft`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_draft_task_conflicts`） |
| 230 行 文1 | 同一アカウント、成功済み、作成後14日以内 | `text_to_video/kling_4_5` | 送信前は判定外（既存タスクの所有者・状態・日時などが必要） |
| 230 行 文2 | 元の文・フレームと設定を再利用して1080pを生成する | `text_to_video/kling_4_5` | 送信前は判定外（生成後の結果で決まる） |
| 379 行 文1 | 4Kの指定には resolution を使わず ratio を使う | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `ratio,additionalProperties=false` |
| 379 行 文2 | HDRは hdr、SDR は sdr または省略 | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `dynamicRange` |
| 379 行 文3 | HDRは4Kのみ | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 規則 `happywan_prime_hdr`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/happywan_prime` |
| 379 行 文4 | ratio の既定は auto_1080p | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 送信前は判定外（省略した値を Runway が決める） |
| 379 行 文5 | 通常版では4Kも dynamicRange も不可 | `image_to_video/happywan`、`text_to_video/happywan`、`video_to_video/happywan` | 宣言 `ratio,additionalProperties=false` |
| 383 行 文1 | auto_4k は全モード対応 | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `ratio`。動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `video_to_video/happywan_prime` |
| 384 行 文1 | UHD 3840×2160はテキストと参照のみ | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `ratio`。画像入力の規則 `happywan_prime_frame_ratio`（`test_runway_happywan_prime_uhd_keyframe`）。動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/happywan_prime`、`video_to_video/happywan_prime` |
| 385 行 文1 | DCI 4096×2160はテキストと参照のみ | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `ratio`。画像入力の規則 `happywan_prime_frame_ratio`（`test_runway_video_rejects_documented_invalid_inputs`）。動画入力の規則 `happywan_video_mode`（`test_runway_video_edit_fixed_ratio`）。代表例は `image_to_video/happywan_prime`、`video_to_video/happywan_prime` |
| 386 行 文1 | 3336×2502はテキスト、参照、キーフレームで使用可 | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `ratio`。動画入力の規則 `happywan_video_mode`（`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/happywan_prime` |
| 387 行 文1 | 2880×2880はテキスト、参照、キーフレームで使用可 | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `ratio`。動画入力の規則 `happywan_video_mode`（`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/happywan_prime` |
| 388 行 文1 | 2502×3336はテキスト、参照、キーフレームで使用可 | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `ratio`。動画入力の規則 `happywan_video_mode`（`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/happywan_prime` |
| 389 行 文1 | 2160×3840はテキスト、参照、キーフレームで使用可 | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `ratio`。動画入力の規則 `happywan_video_mode`（`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/happywan_prime` |
| 390 行 文1 | 4410×1890はテキスト、参照、キーフレームで使用可 | `image_to_video/happywan_prime`、`text_to_video/happywan_prime`、`video_to_video/happywan_prime` | 宣言 `ratio`。動画入力の規則 `happywan_video_mode`（`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/happywan_prime` |
| 404 行 文1 | 単一 URI または first・last 付き配列はキーフレーム | `image_to_video/happywan_prime` | 宣言 `promptImage`。規則 `keyframes_without_other_media`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/happywan` |
| 404 行 文2 | 画風用の参照画像には位置を付けない | `image_to_video/happywan_prime` | 規則 `keyframes_without_other_media`（`test_runway_keyframes_exclude_unpositioned_images`） |
| 415 行 文1 | reference は表の全4K比率に対応 | `video_to_video/happywan_prime` | 宣言 `ratio`。動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`） |
| 415 行 文2 | 編集と延長で4Kを出すには auto_4k | `video_to_video/happywan_prime` | 動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_video_edit_fixed_ratio`） |
| 415 行 文3 | 延長時は追加する長さを duration で指定できる | `video_to_video/happywan_prime` | 宣言 `duration`。動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `video_to_video/happywan` |
| 415 行 文4 | 編集時は元の尺を維持するため duration を省く | `video_to_video/happywan_prime` | 動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `video_to_video/happywan` |
| 432 行 文1 | 4Kのピクセル比率を使えるのはテキスト・画像入力と動画の reference | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `ratio`。動画入力の規則 `seedance_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/seedance2_5`、`video_to_video/seedance2_6` |
| 432 行 文2 | 指定は ratio のみで resolution 欄は使わない | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `ratio,additionalProperties=false` |
| 432 行 文3 | 既定は720pの1280×720 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 送信前は判定外（省略した値を Runway が決める） |
| 436 行 文1 | 21対9は3840×1646 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `ratio` |
| 437 行 文1 | 16対9は3840×2160 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `ratio` |
| 438 行 文1 | 4対3は3840×2880 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `ratio` |
| 439 行 文1 | 1対1は3840×3840 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `ratio` |
| 440 行 文1 | 3対4は2880×3840 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `ratio` |
| 441 行 文1 | 9対16は2160×3840 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `ratio` |
| 454 行 文1 | 4〜30秒または auto | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `duration` |
| 454 行 文2 | 延長と編集では ratio を指定できず、4Kにならない | `video_to_video/seedance2_5` | 動画入力の規則 `seedance_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_video_edit_fixed_ratio`）。送信前は判定外（生成後の結果で決まる）。代表例は `video_to_video/seedance2_5`、`video_to_video/seedance2_6` |
| 454 行 文3 | 下書きは480p、再生成は1080pで4K不可との記載 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`） |
| 458 行 文1 | 480p下書きから1080pに再生成できる | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `draft,draftTaskId`。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`） |
| 462 行 文1 | 3経路とも通常の要求に draft=true を付ける | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `draft` |
| 462 行 文2 | 文、比率、長さ（auto を含む）、参照、音声、seed は通常と同じ | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `promptText,ratio,duration,references,audio,seed` |
| 464 行 文1 | 下書きは常に480pの MP4 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 規則 `seedance_preview_format`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/seedance2_5` |
| 464 行 文2 | draft=true では MOV 禁止。1080p再生成も MP4 との記載 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 規則 `seedance_preview_format`（`test_runway_video_rejects_documented_invalid_inputs`）。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`）。代表例は `text_to_video/seedance2_5` |
| 464 行 文3 | 720p以上の比率も可。下書きは同じ比率の480pで横長854×480、縦長480×854 | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 宣言 `ratio`。送信前は判定外（生成後の結果で決まる） |
| 476 行 文1 | 実行状態が成功になるまで待つ | `image_to_video/seedance2_5`、`text_to_video/seedance2_5`、`video_to_video/seedance2_5` | 送信前は判定外（既存タスクの所有者・状態・日時などが必要） |
| 476 行 文2 | 返されたタスク ID で再生成する | `text_to_video/seedance2_5` | 宣言 `draftTaskId` |
| 480 行 文1 | 画像・動画由来の下書きもテキスト生成先で再生成する | `text_to_video/seedance2_5` | 宣言 `draftTaskId` |
| 480 行 文2 | model と draftTaskId のみとの記載 | `text_to_video/seedance2_5` | 規則 `seedance_draft`（`test_runway_video_rejects_documented_invalid_inputs`）。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`） |
| 480 行 文3 | 文・参照・長さ・seed・音声を引き継ぎ、auto の場合は実尺を使う | `text_to_video/seedance2_5` | 送信前は判定外（生成後の結果で決まる） |
| 480 行 文4 | 文・比率・長さ・seed・音声・参照・draft は再生成と併記不可 | `text_to_video/seedance2_5` | 規則 `seedance_draft`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_draft_task_conflicts`） |
| 489 行 文1 | 同一アカウント、成功済み、draft=true の下書きが必要 | `text_to_video/seedance2_5` | 送信前は判定外（既存タスクの所有者・状態・日時などが必要） |
| 489 行 文2 | 期限は作成後7日との記載 | `text_to_video/seedance2_5` | 送信前は判定外（既存タスクの所有者・状態・日時などが必要） |
| 489 行 文3 | 下書きと同じ比率で1080pとの記載 | `text_to_video/seedance2_5` | 実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`）。送信前は判定外（生成後の結果で決まる） |
| 493 行 文1 | mode で主動画の用途を指定する | `video_to_video/seedance2_5` | 宣言 `mode,promptVideo` |
| 497 行 文1 | 既定の reference は duration、ratio を受け付ける | `video_to_video/seedance2_5` | 宣言 `mode,duration,ratio` |
| 498 行 文1 | extend は文が必要で ratio は不可 | `video_to_video/seedance2_5` | 動画入力の規則 `seedance_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `video_to_video/seedance2_5`、`video_to_video/seedance2_6` |
| 499 行 文1 | edit は文と duration=auto が必要で ratio は不可 | `video_to_video/seedance2_5` | 動画入力の規則 `seedance_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_seedance_edit_prompt`、`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/seedance2_5`、`video_to_video/seedance2_5_flash` |
| 501 行 文1 | 編集・延長時は元の縦横比を維持する | `video_to_video/seedance2_5` | 送信前は判定外（生成後の結果で決まる） |
| 501 行 文2 | 入力が720p超なら1080p、ほかは720pになる | `video_to_video/seedance2_5` | 送信前は判定外（生成後の結果で決まる） |

## OpenAPI の説明文

各節の `/v1/` に続く経路名と、表のモデル名を `/` でつなぐと、下の一覧と同じモデル ID になる。
`POST` は操作の説明、ほかの位置は該当モデルのリクエスト schema から properties を省いて記した。

### `/v1/image_to_video` の説明文

| 位置 | 制約の要旨 | モデル ID の末尾 | 扱い |
| --- | --- | --- | --- |
| `POST` 文1 | 画像を入力して動画を生成する | この経路の全35組 | 宣言 `promptImage` |
| `promptText` 文1 | 空でない文字列を UTF-16 で最大1,000単位とする | `gen4.5`、`gen4_turbo`、`veo3.1`、`veo3.1_fast` | 宣言 `VisualPrompt`。規則 `_check_prompt_length`（`test_runway_veo_prompt_counts_utf16_units`）。代表例は `image_to_video/veo3.1` |
| `promptText` 文2 | 出力の内容を詳しく記述する | `gen4.5`、`gen4_turbo`、`veo3.1`、`veo3.1_fast` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| `promptImage.anyOf[0]` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | この経路の全35組 | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `promptImage.anyOf[1].items.uri` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | `gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`gen4.5`、`gen4_turbo`、`grok_imagine_1_5`、`grok_imagine_1_5_lite`、`h3_max`、`hailuo3_highspeed`、`hailuo3_lite`、`happyhorse_1_0`、`happywan`、`happywan_prime`、`kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[0]` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[1].items.uri` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.items.uri` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | `hailuo3_highspeed`、`hailuo3_lite`、`kling_4`、`kling_4_flash` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `promptImage.anyOf[0].anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | この経路の全35組 | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `promptImage.anyOf[1].items.uri.anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | `gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`gen4.5`、`gen4_turbo`、`grok_imagine_1_5`、`grok_imagine_1_5_lite`、`h3_max`、`hailuo3_highspeed`、`hailuo3_lite`、`happyhorse_1_0`、`happywan`、`happywan_prime`、`kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[0].anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[1].items.uri.anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.items.uri.anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | `hailuo3_highspeed`、`hailuo3_lite`、`kling_4`、`kling_4_flash` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `promptImage.anyOf[0].anyOf[1]` 文1 | Runway のアップロード URI を使える | この経路の全35組 | 宣言 `UploadURI` |
| `promptImage.anyOf[1].items.uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`gen4.5`、`gen4_turbo`、`grok_imagine_1_5`、`grok_imagine_1_5_lite`、`h3_max`、`hailuo3_highspeed`、`hailuo3_lite`、`happyhorse_1_0`、`happywan`、`happywan_prime`、`kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 宣言 `UploadURI` |
| `references.anyOf[0].anyOf[1]` 文1 | Runway のアップロード URI を使える | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `UploadURI` |
| `references.anyOf[1].items.uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `UploadURI` |
| `referenceAudio.items.uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 宣言 `UploadURI` |
| `referenceVideos.items.uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4_flash`、`wan3`、`wan3_prime` | 宣言 `UploadURI` |
| `references.items.uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `hailuo3_highspeed`、`hailuo3_lite`、`kling_4`、`kling_4_flash` | 宣言 `UploadURI` |
| `promptImage.anyOf[0].anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | この経路の全35組 | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `promptImage.anyOf[1].items.uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`gen4.5`、`gen4_turbo`、`grok_imagine_1_5`、`grok_imagine_1_5_lite`、`h3_max`、`hailuo3_highspeed`、`hailuo3_lite`、`happyhorse_1_0`、`happywan`、`happywan_prime`、`kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[0].anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[1].items.uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `referenceAudio.items.uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `referenceVideos.items.uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4_flash`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.items.uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `hailuo3_highspeed`、`hailuo3_lite`、`kling_4`、`kling_4_flash` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `promptImage.anyOf[1]` 文1 | 動画に使う画像をオブジェクトの配列で指定する | `gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`gen4.5`、`gen4_turbo`、`grok_imagine_1_5`、`grok_imagine_1_5_lite`、`h3_max`、`happyhorse_1_0`、`kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`pixverse_v7`、`veo3.1`、`veo3.1_fast` | 宣言 `promptImage.anyOf[1]` |
| `promptImage.anyOf[1]` 文2 | 先頭フレームのみ指定できる | `gemini_omni_flash`、`gen4.5`、`gen4_turbo`、`grok_imagine_1_5`、`grok_imagine_1_5_lite`、`happyhorse_1_0`、`pixverse_v7` | 宣言 `promptImage.anyOf[1]` |
| `promptImage.anyOf[1].items.position` 文1 | 画像の位置を指定する | `gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`gen4.5`、`gen4_turbo`、`grok_imagine_1_5`、`grok_imagine_1_5_lite`、`h3_max`、`happyhorse_1_0`、`happywan`、`happywan_prime`、`kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 宣言 `promptImage.anyOf[1].items.position` |
| `references.anyOf[1].items.position` 文1 | 画像の位置を指定する | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `references.anyOf[1].items.position` |
| `promptImage.anyOf[1].items.position` 文2 | first は動画の先頭を指定する | `gemini_omni_flash`、`gen4.5`、`gen4_turbo`、`grok_imagine_1_5`、`grok_imagine_1_5_lite`、`happyhorse_1_0`、`pixverse_v7` | 宣言 `promptImage.anyOf[1].items.position` |
| `seed` 文1 | seed 省略時は無作為に選ぶ | `gen4.5`、`gen4_turbo`、`h3_max`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 送信前は判定外（省略した値を Runway が決める） |
| `seed` 文2 | 整数の seed を変えると同じ入力から別の結果を得られる | `gen4.5`、`gen4_turbo`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 宣言 `seed`。送信前は判定外（生成後の結果で決まる） |
| `seed` 文3 | 同じ入力と seed なら似た結果になる | `gen4.5`、`gen4_turbo`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 送信前は判定外（生成後の結果で決まる） |
| `ratio` 文1 | 動画の解像度を指定する | `gen4.5`、`gen4_turbo`、`grok_imagine_1_5_lite`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 宣言 `ratio` |
| `duration` 文1 | 出力の長さを秒数で指定する | `gen4.5`、`gen4_turbo`、`grok_imagine_1_5`、`grok_imagine_1_5_lite`、`h3_max`、`hailuo3`、`happyhorse_1_0`、`happywan`、`happywan_prime`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`pixverse_v7`、`veo3.1`、`veo3.1_fast`、`wan3`、`wan3_prime` | 宣言 `duration` |
| `duration` 文2 | 2〜10の整数 | `gen4.5` | 宣言 `duration` |
| `contentModeration` 文1 | 審査の設定をオブジェクトで指定する | `gen4.5`、`gen4_turbo` | 宣言 `contentModeration` |
| `contentModeration.publicFigureThreshold` 文1 | low では著名人に関する審査を緩める | `gen4.5`、`gen4_turbo` | 宣言 `contentModeration.publicFigureThreshold` |
| `outputFormat` 文1 | 出力コンテナまたは符号化方式を指定する | `gen4.5` | 宣言 `outputFormat` |
| `outputFormat` 文2 | mp4 が既定で H.264 を出力する | `gen4.5` | 宣言 `outputFormat`。送信前は判定外（省略した値を Runway が決める） |
| `outputFormat` 文3 | prores は ProRes の MOV を出力する | `gen4.5` | 宣言 `outputFormat` |
| `outputFormat` 文4 | png_sequence は PNG の ZIP。音声があれば WAV も返す | `gen4.5` | 宣言 `outputFormat` |
| `outputFormat` 文5 | HDR、10ビット SDR、マスター、PNG、EXR の各形式を選択可。hdr_prores は 422、422 HQ（既定）、4444 に限定 | `gen4.5` | 宣言 `outputFormat`。規則 `_check_prores_profile`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/gen4.5` |
| `proresProfile` 文1 | ProRes の種別を指定する | `gen4.5` | 宣言 `proresProfile` |
| `proresProfile` 文2 | prores または hdr_prores の場合のみ有効 | `gen4.5` | 規則 `_check_prores_profile`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `proresProfile` 文3 | prores は宣言の全種別を許可し、既定は4444 | `gen4.5` | 宣言 `proresProfile`。規則 `_check_prores_profile`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `proresProfile` 文4 | hdr_prores は 422、422 HQ（既定）、4444 のみ | `gen4.5` | 規則 `_check_prores_profile`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/gen4.5` |
| `promptImage` 文1 | 単一の先頭画像、または先頭を必須とし末尾を任意とする配列 | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`veo3.1`、`veo3.1_fast` | 規則 `first_and_last`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/veo3.1` |
| `promptImage` 文2 | 末尾だけの指定は禁止 | `veo3.1`、`veo3.1_fast` | 規則 `first_and_last`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/veo3.1` |
| `promptImage.anyOf[1]` 文2 | 同じ位置の画像を複数指定できない | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`h3_max`、`kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`veo3.1`、`veo3.1_fast` | 規則 `_check_positions`（`test_runway_duplicate_frame_positions`）。代表例は `image_to_video/h3_max`、`image_to_video/kling_4` |
| `promptImage.anyOf[1].items.position` 文2 | first は先頭、last は末尾を表す | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`h3_max`、`kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`veo3.1`、`veo3.1_fast` | 宣言 `promptImage.anyOf[1].items.position` |
| `audio` 文1 | 音声を生成するかどうかを指定する | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 宣言 `audio` |
| `negativePrompt` 文1 | 動画から除きたい内容を文字列で指定する | `veo3.1`、`veo3.1_fast` | 宣言 `negativePrompt` |
| `providerSettings` 文1 | 複数ショットの設定を指定する | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings` |
| `providerSettings.multiPrompt` 文1 | 複数ショットを区間の配列で指定する | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings.multiPrompt` |
| `providerSettings.multiPrompt` 文2 | 区間ごとにプロンプトと秒数を指定する | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings.multiPrompt[].prompt,duration` |
| `providerSettings.multiPrompt` 文3 | 区間の合計を3〜15秒にする | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 規則 `kling_multishot`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/kling3.0_pro` |
| `providerSettings.multiPrompt` 文4 | intelligence のときは promptText が必要 | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 規則 `kling_multishot`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/kling3.0_pro` |
| `providerSettings.multiPrompt.items.prompt` 文1 | 各区間に文字列のプロンプトを指定する | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `MultiPrompt.prompt` |
| `providerSettings.multiPrompt.items.duration` 文1 | 区間の長さは秒単位 | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `MultiPrompt.duration` |
| `providerSettings.shotType` 文1 | ショットの切り替え方を指定する | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings.shotType` |
| `providerSettings.shotType` 文2 | multiPrompt 指定時の既定は customize | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings.shotType`。送信前は判定外（省略した値を Runway が決める） |
| `promptText` 文1 | 出力の内容を文字列で指定する | `kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `promptText` |
| `promptImage` 文2 | 両端を指定した場合、出力の比率は先頭に従う | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 送信前は判定外（生成後の結果で決まる） |
| `references` 文1 | 参照画像の配列は任意で7枚まで | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 規則 `kling_o3_references`（`test_runway_kling_o3_counts_frames_with_reference_images`、`test_runway_kling_o3_accepts_single_reference_image`）。代表例は `image_to_video/klingO3_standard` |
| `references.anyOf[1]` 文1 | 画像オブジェクトの配列を渡す | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `references.anyOf[1]` |
| `promptImage.anyOf[1]` 文1 | 画像オブジェクトの配列を渡す | `happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `promptImage.anyOf[1]` |
| `references.anyOf[1]` 文2 | first と last はキーフレーム。参照画像では位置を省く | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `references.anyOf[1]` |
| `promptImage.anyOf[1]` 文2 | first と last はキーフレーム。参照画像では位置を省く | `happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `promptImage.anyOf[1]` |
| `references.anyOf[1]` 文3 | キーフレームと位置のない参照画像の混在は禁止 | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 規則 `_check_image_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/klingO3_pro` |
| `promptImage` 文3 | キーフレームと位置のない参照画像の混在は禁止 | `hailuo3`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 規則 `_check_image_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/seedance2_5` |
| `promptImage.anyOf[1]` 文3 | キーフレームと位置のない参照画像の混在は禁止 | `happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 規則 `_check_image_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/seedance2_5` |
| `references.anyOf[1].items.position` 文2 | first と last は先頭と末尾を表す | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `references.anyOf[1].items.position` |
| `promptImage.anyOf[1].items.position` 文2 | first と last は先頭と末尾を表す | `happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `promptImage.anyOf[1].items.position` |
| `references.anyOf[1].items.position` 文3 | 参照画像の位置は省略する | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `references.anyOf[1].items.position` |
| `promptImage.anyOf[1].items.position` 文3 | 参照画像の位置は省略する | `happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `promptImage.anyOf[1].items.position` |
| `promptImage` 文1 | 画像を単一または配列で指定する | `hailuo3`、`happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 宣言 `promptImage` |
| `promptImage` 文2 | 先頭・末尾には位置を付け、参照画像には付けない | `hailuo3`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 宣言 `promptImage` |
| `promptImage` 文3 | 先頭・末尾には位置を付け、参照画像には付けない | `happywan`、`happywan_prime` | 宣言 `promptImage` |
| `promptText` 文1 | 空でない文字列で出力を説明する | `h3_max`、`hailuo3`、`wan3`、`wan3_prime` | 宣言 `promptText` |
| `resolution` 文1 | 出力解像度を指定する | `grok_imagine_1_5`、`h3_max`、`hailuo3` | 宣言 `resolution` |
| `resolution` 文2 | 768p と 2K を選べる | `hailuo3` | 宣言 `resolution` |
| `ratio` 文1 | 出力の縦横比を選ぶ | `hailuo3` | 宣言 `ratio` |
| `ratio` 文2 | adaptive は画像か動画がある場合のみ。テキスト単独では具体的な比率が必要 | `hailuo3` | 宣言 `promptImage` |
| `referenceAudio` 文1 | 音声参照の配列は任意 | `hailuo3`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 宣言 `referenceAudio` |
| `referenceAudio` 文2 | 参照音声には文が必要で、合計15秒以内 | `hailuo3` | 宣言 `promptText`。送信前は判定外（実際の尺が必要） |
| `referenceAudio.items` 文1 | 音声を補助入力として使用する | `hailuo3`、`happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 宣言 `referenceAudio.items` |
| `referenceAudio.items.uri` 文1 | 音声を HTTPS、Runway、data URI で指定する | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `referenceAudio.items.uri.anyOf[0]` 文1 | 音声は HTTPS、アップロード URI または5 MBまでの base64 data URI | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `cfgScale` 文1 | 生成の自由度を数値で指定する | `kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard` | 宣言 `cfgScale` |
| `cfgScale` 文2 | 0で自由度が最大、1で指示への追従が最大 | `kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard` | 宣言 `cfgScale` |
| `cfgScale` 文3 | 既定は0.5 | `kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard` | 宣言 `cfgScale` |
| `promptText` 文1 | 動きの説明は UTF-16 で2,500単位まで | `happyhorse_1_0` | 規則 `happyhorse_prompt_length`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/happyhorse_1_0` |
| `resolution` 文1 | 出力品質を選択する | `happyhorse_1_0` | 宣言 `resolution` |
| `ratio` 文1 | 出力品質を選択する | `kling_4` | 宣言 `ratio` |
| `resolution` 文2 | 出力は画像と同じ縦横比 | `grok_imagine_1_5`、`happyhorse_1_0`、`pixverse_v7` | 送信前は判定外（生成後の結果で決まる） |
| `promptImage` 文1 | 先頭画像か、先頭と任意の末尾の配列を受け付ける | `kling2.5_turbo_pro` | 規則 `first_and_last`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/gemini_omni_flash_1.1` |
| `promptImage` 文2 | 画像に合わせるため ratio 欄は使えない | `kling2.5_turbo_pro` | 宣言 `additionalProperties=false` |
| `duration` 文1 | 出力動画の長さは秒単位 | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`kling2.5_turbo_pro`、`kling_4`、`kling_4_flash` | 宣言 `duration` |
| `duration` 文2 | 既定は5秒 | `kling2.5_turbo_pro` | 送信前は判定外（省略した値を Runway が決める） |
| `promptText` 文1 | 任意の文を10,000文字まで受け付ける | `seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `promptText` |
| `bitrate` 文1 | 出力ビットレートを選択する | `seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `bitrate` |
| `bitrate` 文2 | high では容量と細部の再現性が増す | `seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `bitrate` |
| `bitrate` 文3 | 既定は standard | `seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `bitrate` |
| `duration` 文1 | 秒数または自動決定の auto を指定する | `seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `duration` |
| `ratio` 文2 | 先頭か末尾があれば形はその画像に従い、ratio は解像度だけを指定する | `seedance2` | 宣言 `ratio`。送信前は判定外（生成後の結果で決まる） |
| `ratio` 文3 | 先頭か末尾があれば形はその画像に従い、ratio は解像度だけを指定する | `seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `ratio`。送信前は判定外（生成後の結果で決まる） |
| `referenceAudio` 文2 | 音声の合計は15秒まで | `seedance2`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 送信前は判定外（実際の尺が必要） |
| `ratio` 文2 | 出力は480pと720pのみ | `seedance2_fast` | 宣言 `ratio` |
| `ratio` 文2 | 出力は480pと720pのみ | `seedance2_mini` | 宣言 `ratio` |
| `promptImage` 文1 | 入力画像を先頭に使う | `gemini_omni_flash` | 宣言 `promptImage` |
| `promptImage` 文2 | 指定できるのは先頭のみ | `gemini_omni_flash` | 宣言 `promptImage` |
| `promptText` 文1 | 先頭からの変化を説明する文は任意 | `gemini_omni_flash` | 宣言 `promptText` |
| `ratio` 文1 | 横1280×720か縦720×1280 | `gemini_omni_flash` | 宣言 `ratio` |
| `duration` 文1 | 3〜10秒の整数 | `gemini_omni_flash` | 宣言 `duration` |
| `promptImage` 文1 | 入力画像は開始フレーム | `grok_imagine_1_5`、`grok_imagine_1_5_lite` | 宣言 `promptImage` |
| `promptImage` 文2 | 画像の幅÷高さは0.4〜2.5で、動画も同じ比率 | `grok_imagine_1_5`、`grok_imagine_1_5_lite` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| `promptText` 文1 | 動きや変化を説明する文は任意 | `grok_imagine_1_5`、`grok_imagine_1_5_lite` | 宣言 `promptText` |
| `audio` 文1 | 動画に音声を付けるか指定する | `happywan`、`happywan_prime`、`wan3`、`wan3_prime` | 宣言 `audio` |
| `ratio` 文1 | 幅と高さで解像度を指定する | `wan3`、`wan3_prime` | 宣言 `ratio` |
| `ratio` 文2 | キーフレーム利用時は auto_480p、auto_720p、auto_1080p のみ | `wan3`、`wan3_prime` | 画像入力の規則 `wan_keyframe_ratio`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/wan3` |
| `referenceVideos` 文1 | 参照動画の配列は任意 | `wan3`、`wan3_prime` | 宣言 `referenceVideos` |
| `referenceVideos` 文2 | 参照動画の合計は15秒まで | `wan3`、`wan3_prime` | 送信前は判定外（実際の尺が必要） |
| `referenceVideos.items` 文1 | 追加の映像を参照に使う | `happywan`、`happywan_prime`、`wan3`、`wan3_prime` | 宣言 `referenceVideos.items` |
| `referenceVideos.items.uri` 文1 | 動画を HTTPS、Runway、data URI で指定する | `happywan`、`happywan_prime`、`kling_4_flash`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `referenceVideos.items.uri.anyOf[0]` 文1 | 動画は HTTPS、アップロード URI または5 MBまでの base64 data URI | `hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4_flash`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `promptImage` 文1 | 先頭画像または先頭と任意の末尾から成る配列を渡す | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 規則 `first_and_last`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/gemini_omni_flash_1.1` |
| `promptText` 文1 | フレーム間の変化を空でない文で記述する | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `promptText` |
| `ratio` 文1 | 出力の解像度と比率を指定する | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `ratio` |
| `duration` 文2 | auto なら長さはモデルが選ぶ | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `duration` |
| `duration` 文3 | 数値の場合は3〜10秒 | `gemini_omni_flash_1.1` | 宣言 `duration` |
| `promptImage` 文1 | 先頭画像または先頭と任意の末尾の配列を渡す | `h3_max` | 規則 `first_and_last`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/gemini_omni_flash_1.1` |
| `promptImage` 文2 | 末尾を指定するには先頭も必要 | `h3_max` | 規則 `first_and_last`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/gemini_omni_flash_1.1` |
| `promptImage` 文3 | 画像は縦横とも256 px以上 | `h3_max` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| `resolution` 文2 | 480pまたは768p | `h3_max` | 宣言 `resolution` |
| `promptExpansionMode` 文1 | プロンプトの書き換え方を指定する | `h3_max` | 宣言 `promptExpansionMode` |
| `promptExpansionMode` 文2 | disabled は書き換えなし | `h3_max` | 宣言 `promptExpansionMode` |
| `promptExpansionMode` 文3 | balanced が既定で短く書き換える | `h3_max` | 宣言 `promptExpansionMode` |
| `promptExpansionMode` 文4 | quality は時間をかけて書き換える | `h3_max` | 宣言 `promptExpansionMode` |
| `seed` 文2 | 同じ結果を再現するには disabled が必要 | `h3_max` | 送信前は判定外（生成後の結果で決まる） |
| `promptText` 文1 | 説明文は任意で15,000文字まで | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 宣言 `promptText` |
| `outputFormat` 文1 | 出力コンテナを指定する | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 宣言 `outputFormat` |
| `outputFormat` 文2 | mov は色の精度を保つ | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 宣言 `outputFormat` |
| `outputFormat` 文3 | 既定は mp4 | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 送信前は判定外（省略した値を Runway が決める） |
| `outputFormat` 文4 | 下書きは MP4 限定、再生成は MP4 と MOV が可能 | `seedance2_5` | 規則 `seedance_preview_format`（`test_runway_video_rejects_documented_invalid_inputs`）。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`）。代表例は `text_to_video/seedance2_5` |
| `ratio` 文2 | 480p、720p、1080p、4K を選べる | `seedance2_5` | 宣言 `ratio` |
| `referenceAudio` 文2 | 音声の合計は30秒まで | `seedance2_5` | 送信前は判定外（実際の尺が必要） |
| `draft` 文1 | draft で480pの下書きを生成する | `seedance2_5` | 宣言 `draft` |
| `draft` 文2 | 返された ID を text_to_video に渡し1080pか4Kに再生成できる | `seedance2_5` | 宣言 `text_to_video/seedance2_5.draftTaskId`。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`） |
| `draft` 文3 | 作成から14日以内に再生成する | `kling_4_5`、`seedance2_5` | 送信前は判定外（既存タスクの所有者・状態・日時などが必要） |
| `draft` 文4 | 既定は false | `kling_4_5`、`seedance2_5` | 送信前は判定外（省略した値を Runway が決める） |
| `hdr` 文4 | 既定は false | `kling_4` | 送信前は判定外（省略した値を Runway が決める） |
| `ratio` 文2 | 出力は入力画像の比率を維持する | `grok_imagine_1_5_lite` | 送信前は判定外（生成後の結果で決まる） |
| `ratio` 文3 | auto_1080p は720pから拡大する | `grok_imagine_1_5_lite` | 宣言 `ratio` |
| `promptImage` 文1 | 単独の先頭、または先頭と任意の中間・末尾を指定する | `kling_4` | 規則 `kling4_frames`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `promptImage` 文2 | 先頭と同じ比率の動画になる | `kling_4` | 送信前は判定外（生成後の結果で決まる） |
| `promptImage.anyOf[1]` 文1 | 先頭1枚、中間8枚まで、末尾は任意 | `kling_4` | 規則 `kling4_frames`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_duplicate_frame_positions`） |
| `ratio` 文2 | 入力媒体の構図を保つ | `kling_4` | 送信前は判定外（生成後の結果で決まる） |
| `promptText` 文1 | 映像の説明を文字列で渡す | `kling_4`、`kling_4_5`、`kling_4_flash` | 宣言 `promptText` |
| `references` 文1 | 人物・物・スタイルの参照画像を指定する | `kling_4` | 宣言 `references` |
| `references` 文2 | フレームと参照画像は合計10枚以内 | `kling_4` | 規則 `kling4_frames`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `referenceVideos` 文1 | 参照動画は5本まで、合計30秒以内 | `kling_4` | 宣言 `referenceVideos`。送信前は判定外（実際の尺が必要） |
| `hdr` 文1 | 10ビット HDR 出力を選べる | `kling_4` | 宣言 `hdr` |
| `hdr` 文2 | HDR は1080pか4Kのみ | `kling_4` | 規則 `kling_hdr`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/kling_4` |
| `duration` 文3 | 数値の場合は3〜15秒 | `gemini_omni_flash_1.2` | 宣言 `duration` |
| `promptImage` 文1 | 先頭フレームを指定する | `kling_4_flash` | 宣言 `promptImage` |
| `promptImage` 文2 | 入力画像の構図を保つ | `kling_4_flash` | 送信前は判定外（生成後の結果で決まる） |
| `promptText` 文1 | 出力を記述する文字列 | `hailuo3_highspeed`、`hailuo3_lite` | 宣言 `promptText` |
| `resolution` 文1 | 出力の解像度を指定する | `hailuo3_highspeed`、`hailuo3_lite`、`pixverse_v7` | 宣言 `resolution` |
| `referenceVideos.items.uri` 文1 | MP4 または MOV、2〜15秒、22〜62 fps | `hailuo3_highspeed`、`hailuo3_lite` | 規則 `reference_video_formats`（`test_runway_video_enforces_model_specific_input_formats`）。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要）。代表例は `text_to_video/pixverse_v7` |
| `referenceVideos.items.uri` 文2 | 境界に近いフレームレートは24〜60 fpsへ正規化する | `hailuo3_highspeed`、`hailuo3_lite` | 送信前は判定外（生成後の結果で決まる） |
| `ratio` 文2 | 480pと720pを選べる | `seedance2_5_flash` | 宣言 `ratio` |
| `referenceAudio` 文2 | 音声合計は30秒未満 | `seedance2_5_flash`、`seedance2_6` | 送信前は判定外（実際の尺が必要） |
| `promptImage` 文2 | 単一 URI は先頭として扱う | `happywan`、`happywan_prime` | 規則 `keyframes_without_other_media`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/happywan` |
| `promptImage` 文4 | キーフレームは位置なし画像、動画・音声参照と排他 | `happywan`、`happywan_prime` | 規則 `keyframes_without_other_media`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_keyframes_exclude_unpositioned_images`）。代表例は `image_to_video/happywan`、`image_to_video/happywan_prime`、`image_to_video/wan3_prime` |
| `promptText` 文1 | 出力を記述する文 | `happywan`、`happywan_prime` | 宣言 `promptText` |
| `promptText` 文2 | 参照は種類別に追加順の番号で呼ぶ | `happywan`、`happywan_prime` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| `ratio` 文1 | 幅と高さ、または480p・720p・1080pの自動比率を指定する | `happywan` | 宣言 `ratio` |
| `referenceVideos` 文1 | 任意の参照動画は各2〜45秒 | `happywan`、`happywan_prime` | 宣言 `referenceVideos`。送信前は判定外（実際の尺が必要） |
| `referenceVideos` 文2 | 動画の合計は45秒まで | `happywan`、`happywan_prime` | 送信前は判定外（実際の尺が必要） |
| `referenceVideos` 文4 | 単一画像や位置付き配列とは併用できない | `happywan`、`happywan_prime` | 規則 `keyframes_without_other_media`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/wan3_prime` |
| `referenceAudio` 文3 | 単一画像や位置付き配列とは併用できない | `happywan`、`happywan_prime` | 規則 `keyframes_without_other_media`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/happywan` |
| `referenceAudio` 文1 | 任意の参照音声は各2〜45秒 | `happywan`、`happywan_prime` | 宣言 `referenceAudio`。送信前は判定外（実際の尺が必要） |
| `referenceAudio` 文2 | 音声の合計は45秒まで | `happywan`、`happywan_prime` | 送信前は判定外（実際の尺が必要） |
| `ratio` 文1 | 幅と高さまたは480p・720p・1080p（既定）・4Kの自動比率 | `happywan_prime` | 宣言 `ratio` |
| `ratio` 文2 | キーフレームは3840×2160と4096×2160を指定できない | `happywan_prime` | 画像入力の規則 `happywan_prime_frame_ratio`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_happywan_prime_uhd_keyframe`） |
| `ratio` 文3 | この2サイズには位置なし画像を使う | `happywan_prime` | 画像入力の規則 `happywan_prime_frame_ratio`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_happywan_prime_uhd_keyframe`） |
| `dynamicRange` 文1 | 動画のダイナミックレンジを選ぶ | `happywan_prime` | 宣言 `dynamicRange` |
| `dynamicRange` 文2 | 既定は sdr | `happywan_prime` | 送信前は判定外（省略した値を Runway が決める） |
| `dynamicRange` 文3 | hdr には4Kが必要 | `happywan_prime` | 規則 `happywan_prime_hdr`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/happywan_prime` |
| `dynamicRange` 文4 | 4K は SDR と HDR の両方で10ビット HEVC MP4 | `happywan_prime` | 送信前は判定外（生成後の結果で決まる） |
| `promptImage` 文1 | 先頭の単一 URI または先頭・末尾の2枚まで | `kling_4_5` | 宣言 `promptImage`。画像の末尾指定で文がなければ実測400。規則 `kling45_last_frame`（`test_runway_kling_45_requires_prompt_for_last_frame`） |
| `promptImage` 文2 | 画像と同じ比率で出力する | `kling_4_5` | 送信前は判定外（生成後の結果で決まる） |
| `promptImage.anyOf[1]` 文1 | 配列は first と last の一方または両方で1〜2枚 | `kling_4_5` | 宣言 `promptImage`。画像の末尾指定で文がなければ実測400。規則 `kling45_last_frame`（`test_runway_kling_45_requires_prompt_for_last_frame`） |
| `promptImage.anyOf[1]` 文2 | 片側のみ可。末尾には promptText が必要 | `kling_4_5` | 画像の末尾指定で文がなければ実測400。規則 `kling45_last_frame`（`test_runway_kling_45_requires_prompt_for_last_frame`） |
| `ratio` 文1 | 出力品質を指定する | `kling_4_5` | 宣言 `ratio` |
| `ratio` 文2 | 画像の比率を保ち、auto_480p は下書きになる | `kling_4_5` | 宣言 `ratio`。送信前は判定外（生成後の結果で決まる） |
| `duration` 文1 | 3〜45秒か auto。自動判定できなければ30秒 | `kling_4_5` | 宣言 `duration` |
| `draft` 文1 | draft で1080pの代わりに480pを出力する | `kling_4_5` | 宣言 `draft` |
| `draft` 文2 | 下書きの ID を text_to_video に渡し1080pにできる | `kling_4_5` | 宣言 `text_to_video/kling_4_5.draftTaskId`。テキスト生成先での再生成の規則 `kling45_draft`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/kling_4_5` |
| `promptImage` 文1 | 入力は動画の先頭画像 | `pixverse_v7` | 宣言 `promptImage` |
| `promptImage` 文2 | 画像と同じ比率で出力する | `pixverse_v7` | 送信前は判定外（生成後の結果で決まる） |
| `audio` 文1 | 音声を同時生成するかを指定する | `pixverse_v7` | 宣言 `audio` |
| `seed` 文1 | seed 省略時は無作為に選ぶ | `pixverse_v7` | 送信前は判定外（省略した値を Runway が決める） |
| `seed` 文2 | 同一の seed と入力でも結果が変わり得る | `pixverse_v7` | 送信前は判定外（生成後の結果で決まる） |
| `promptText` 文1 | 先頭画像からの変化を指定する文は任意 | `pixverse_v7` | 宣言 `promptText` |
| `ratio` 文2 | 720p、1080p、4K を選べる | `seedance2_6` | 宣言 `ratio` |

### `/v1/text_to_video` の説明文

| 位置 | 制約の要旨 | モデル ID の末尾 | 扱い |
| --- | --- | --- | --- |
| `promptText` 文1 | 空でない文字列を UTF-16 で最大1,000単位とする | `gen4.5`、`veo3.1`、`veo3.1_fast` | 宣言 `VisualPrompt`。規則 `_check_prompt_length`（`test_runway_veo_prompt_counts_utf16_units`）。代表例は `text_to_video/veo3.1` |
| `promptText` 文2 | 出力の内容を詳しく記述する | `gen4.5`、`happyhorse_1_0`、`veo3.1`、`veo3.1_fast` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| `references.items.uri` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`grok_imagine_1_5`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4`、`kling_4_flash`、`muse_video_2`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.items.uri.anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`grok_imagine_1_5`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4`、`kling_4_flash`、`muse_video_2`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.items.uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`grok_imagine_1_5`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4`、`kling_4_flash`、`muse_video_2`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 宣言 `UploadURI` |
| `referenceVideos.items.uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 宣言 `UploadURI` |
| `referenceAudio.items.uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `grok_imagine_1_5`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 宣言 `UploadURI` |
| `references.items.uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`grok_imagine_1_5`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4`、`kling_4_flash`、`muse_video_2`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `referenceVideos.items.uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `referenceAudio.items.uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `grok_imagine_1_5`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `seed` 文1 | seed 省略時は無作為に選ぶ | `gen4.5`、`h3_max`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 送信前は判定外（省略した値を Runway が決める） |
| `seed` 文2 | 整数の seed を変えると同じ入力から別の結果を得られる | `gen4.5`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 宣言 `seed`。送信前は判定外（生成後の結果で決まる） |
| `seed` 文3 | 同じ入力と seed なら似た結果になる | `gen4.5`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 送信前は判定外（生成後の結果で決まる） |
| `ratio` 文1 | 動画の解像度を指定する | `gen4.5`、`grok_imagine_1_5_lite`、`happyhorse_1_0`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 宣言 `ratio` |
| `duration` 文1 | 出力の長さを秒数で指定する | `gen4.5`、`grok_imagine_1_5`、`grok_imagine_1_5_lite`、`h3_max`、`hailuo3`、`happyhorse_1_0`、`happywan`、`happywan_prime`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`pixverse_v7`、`veo3.1`、`veo3.1_fast`、`wan3`、`wan3_prime` | 宣言 `duration` |
| `duration` 文2 | 2〜10の整数 | `gen4.5` | 宣言 `duration` |
| `contentModeration` 文1 | 審査の設定をオブジェクトで指定する | `gen4.5` | 宣言 `contentModeration` |
| `contentModeration.publicFigureThreshold` 文1 | low では著名人に関する審査を緩める | `gen4.5` | 宣言 `contentModeration.publicFigureThreshold` |
| `outputFormat` 文1 | 出力コンテナまたは符号化方式を指定する | `gen4.5` | 宣言 `outputFormat` |
| `outputFormat` 文2 | mp4 が既定で H.264 を出力する | `gen4.5` | 宣言 `outputFormat`。送信前は判定外（省略した値を Runway が決める） |
| `outputFormat` 文3 | prores は ProRes の MOV を出力する | `gen4.5` | 宣言 `outputFormat` |
| `outputFormat` 文4 | png_sequence は PNG の ZIP。音声があれば WAV も返す | `gen4.5` | 宣言 `outputFormat` |
| `outputFormat` 文5 | HDR、10ビット SDR、マスター、PNG、EXR の各形式を選択可。hdr_prores は 422、422 HQ（既定）、4444 に限定 | `gen4.5` | 宣言 `outputFormat`。規則 `_check_prores_profile`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `proresProfile` 文1 | ProRes の種別を指定する | `gen4.5` | 宣言 `proresProfile` |
| `proresProfile` 文2 | prores または hdr_prores の場合のみ有効 | `gen4.5` | 規則 `_check_prores_profile`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/gen4.5` |
| `proresProfile` 文3 | prores は宣言の全種別を許可し、既定は4444 | `gen4.5` | 宣言 `proresProfile`。規則 `_check_prores_profile`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/gen4.5` |
| `proresProfile` 文4 | hdr_prores は 422、422 HQ（既定）、4444 のみ | `gen4.5` | 規則 `_check_prores_profile`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `audio` 文1 | 音声を生成するかどうかを指定する | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`veo3.1`、`veo3.1_fast` | 宣言 `audio` |
| `negativePrompt` 文1 | 動画から除きたい内容を文字列で指定する | `veo3.1`、`veo3.1_fast` | 宣言 `negativePrompt` |
| `providerSettings` 文1 | 複数ショットの設定を指定する | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings` |
| `providerSettings.multiPrompt` 文1 | 複数ショットを区間の配列で指定する | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings.multiPrompt` |
| `providerSettings.multiPrompt` 文2 | 区間ごとにプロンプトと秒数を指定する | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings.multiPrompt[].prompt,duration` |
| `providerSettings.multiPrompt` 文3 | 区間の合計を3〜15秒にする | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 規則 `kling_multishot`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/kling3.0_pro` |
| `providerSettings.multiPrompt` 文4 | intelligence のときは promptText が必要 | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 規則 `kling_multishot`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/kling3.0_pro` |
| `providerSettings.multiPrompt.items.prompt` 文1 | 各区間に文字列のプロンプトを指定する | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `MultiPrompt.prompt` |
| `providerSettings.multiPrompt.items.duration` 文1 | 区間の長さは秒単位 | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `MultiPrompt.duration` |
| `providerSettings.shotType` 文1 | ショットの切り替え方を指定する | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings.shotType` |
| `providerSettings.shotType` 文2 | multiPrompt 指定時の既定は customize | `kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings.shotType`。送信前は判定外（省略した値を Runway が決める） |
| `promptText` 文1 | 出力の内容を文字列で指定する | `kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `promptText` |
| `promptText` 文1 | 空でない文字列で出力を説明する | `grok_imagine_1_5`、`grok_imagine_1_5_lite`、`h3_max`、`hailuo3`、`pixverse_v7`、`wan3`、`wan3_prime` | 宣言 `promptText` |
| `resolution` 文1 | 出力解像度を指定する | `grok_imagine_1_5`、`h3_max`、`hailuo3` | 宣言 `resolution` |
| `resolution` 文2 | 768p と 2K を選べる | `hailuo3` | 宣言 `resolution` |
| `ratio` 文1 | 出力の縦横比を選ぶ | `grok_imagine_1_5`、`hailuo3`、`pixverse_v7` | 宣言 `ratio` |
| `ratio` 文2 | adaptive は画像か動画がある場合のみ。テキスト単独では具体的な比率が必要 | `hailuo3` | 画像・動画の参照がない場合（空配列を含む）は `ratio` の省略と `adaptive` を拒む規則 `hailuo_adaptive_ratio`（`test_runway_hailuo_text_only_ratio`） |
| `referenceAudio` 文1 | 音声参照の配列は任意 | `grok_imagine_1_5`、`hailuo3`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 宣言 `referenceAudio` |
| `referenceAudio` 文2 | 参照音声には文が必要で、合計15秒以内 | `hailuo3` | 宣言 `promptText`。送信前は判定外（実際の尺が必要） |
| `referenceAudio.items` 文1 | 音声を補助入力として使用する | `hailuo3`、`happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 宣言 `referenceAudio.items` |
| `referenceAudio.items.uri` 文1 | 音声を HTTPS、Runway、data URI で指定する | `grok_imagine_1_5`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `referenceAudio.items.uri.anyOf[0]` 文1 | 音声は HTTPS、アップロード URI または5 MBまでの base64 data URI | `grok_imagine_1_5`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `cfgScale` 文1 | 生成の自由度を数値で指定する | `kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard` | 宣言 `cfgScale` |
| `cfgScale` 文2 | 0で自由度が最大、1で指示への追従が最大 | `kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard` | 宣言 `cfgScale` |
| `cfgScale` 文3 | 既定は0.5 | `kling2.5_turbo_pro`、`kling3.0_4k`、`kling3.0_pro`、`kling3.0_standard` | 宣言 `cfgScale` |
| `duration` 文1 | 出力動画の長さは秒単位 | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`kling2.5_turbo_pro`、`kling_4`、`kling_4_flash` | 宣言 `duration` |
| `duration` 文2 | 既定は5秒 | `kling2.5_turbo_pro` | 送信前は判定外（省略した値を Runway が決める） |
| `duration` 文3 | 既定は5秒 | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 送信前は判定外（省略した値を Runway が決める） |
| `bitrate` 文1 | 出力ビットレートを選択する | `seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `bitrate` |
| `bitrate` 文2 | high では容量と細部の再現性が増す | `seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `bitrate` |
| `bitrate` 文3 | 既定は standard | `seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `bitrate` |
| `duration` 文1 | 秒数または自動決定の auto を指定する | `seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `duration` |
| `referenceAudio` 文2 | 音声の合計は15秒まで | `seedance2`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 送信前は判定外（実際の尺が必要） |
| `ratio` 文2 | 出力は480pと720pのみ | `seedance2_fast` | 宣言 `ratio` |
| `ratio` 文2 | 出力は480pと720pのみ | `seedance2_mini` | 宣言 `ratio` |
| `ratio` 文1 | 横1280×720か縦720×1280 | `gemini_omni_flash` | 宣言 `ratio` |
| `duration` 文1 | 3〜10秒の整数 | `gemini_omni_flash` | 宣言 `duration` |
| `audio` 文1 | 動画に音声を付けるか指定する | `happywan`、`happywan_prime`、`wan3`、`wan3_prime` | 宣言 `audio` |
| `ratio` 文1 | 幅と高さで解像度を指定する | `wan3`、`wan3_prime` | 宣言 `ratio` |
| `ratio` 文2 | キーフレーム利用時は auto_480p、auto_720p、auto_1080p のみ | `wan3`、`wan3_prime` | 宣言 `ratio` |
| `referenceVideos` 文1 | 参照動画の配列は任意 | `hailuo3`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 宣言 `referenceVideos` |
| `referenceVideos` 文2 | 参照動画の合計は15秒まで | `hailuo3`、`seedance2`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 送信前は判定外（実際の尺が必要） |
| `referenceVideos.items` 文1 | 追加の映像を参照に使う | `hailuo3`、`happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 宣言 `referenceVideos.items` |
| `referenceVideos.items.uri` 文1 | 動画を HTTPS、Runway、data URI で指定する | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`hailuo3`、`happywan`、`happywan_prime`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `referenceVideos.items.uri.anyOf[0]` 文1 | 動画は HTTPS、アップロード URI または5 MBまでの base64 data URI | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini`、`wan3`、`wan3_prime` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `ratio` 文1 | 出力の解像度と比率を指定する | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `ratio` |
| `duration` 文2 | auto なら長さはモデルが選ぶ | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `duration` |
| `duration` 文3 | 数値の場合は3〜10秒 | `gemini_omni_flash_1.1` | 宣言 `duration` |
| `resolution` 文2 | 480pまたは768p | `h3_max` | 宣言 `resolution` |
| `promptExpansionMode` 文1 | プロンプトの書き換え方を指定する | `h3_max` | 宣言 `promptExpansionMode` |
| `promptExpansionMode` 文2 | disabled は書き換えなし | `h3_max` | 宣言 `promptExpansionMode` |
| `promptExpansionMode` 文3 | balanced が既定で短く書き換える | `h3_max` | 宣言 `promptExpansionMode` |
| `promptExpansionMode` 文4 | quality は時間をかけて書き換える | `h3_max` | 宣言 `promptExpansionMode` |
| `seed` 文2 | 同じ結果を再現するには disabled が必要 | `h3_max` | 送信前は判定外（生成後の結果で決まる） |
| `promptText` 文1 | 説明文は任意で15,000文字まで | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 宣言 `promptText` |
| `outputFormat` 文1 | 出力コンテナを指定する | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 宣言 `outputFormat` |
| `outputFormat` 文2 | mov は色の精度を保つ | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 宣言 `outputFormat` |
| `outputFormat` 文3 | 既定は mp4 | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 送信前は判定外（省略した値を Runway が決める） |
| `outputFormat` 文4 | 下書きは MP4 限定、再生成は MP4 と MOV が可能 | `seedance2_5` | 規則 `seedance_preview_format`（`test_runway_video_rejects_documented_invalid_inputs`）。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`） |
| `ratio` 文2 | 480p、720p、1080p、4K を選べる | `seedance2_5` | 宣言 `ratio` |
| `draft` 文1 | draft で480pの下書きを生成する | `seedance2_5` | 宣言 `draft` |
| `draft` 文2 | 返された ID を text_to_video に渡し1080pか4Kに再生成できる | `seedance2_5` | 宣言 `text_to_video/seedance2_5.draftTaskId`。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`） |
| `draft` 文3 | 作成から14日以内に再生成する | `kling_4_5`、`seedance2_5` | 送信前は判定外（既存タスクの所有者・状態・日時などが必要） |
| `draft` 文4 | 既定は false | `kling_4_5`、`seedance2_5` | 送信前は判定外（省略した値を Runway が決める） |
| `hdr` 文4 | 既定は false | `kling_4` | 送信前は判定外（省略した値を Runway が決める） |
| `promptText` 文1 | 映像の説明を文字列で渡す | `kling_4`、`kling_4_5`、`kling_4_flash` | 宣言 `promptText` |
| `references` 文1 | 人物・物・スタイルの参照画像を指定する | `kling_4` | 宣言 `references` |
| `references` 文2 | フレームと参照画像は合計10枚以内 | `kling_4` | 宣言 `references` |
| `referenceVideos` 文1 | 参照動画は5本まで、合計30秒以内 | `kling_4` | 宣言 `referenceVideos`。送信前は判定外（実際の尺が必要） |
| `hdr` 文1 | 10ビット HDR 出力を選べる | `kling_4` | 宣言 `hdr` |
| `hdr` 文2 | HDR は1080pか4Kのみ | `kling_4` | 規則 `kling_hdr`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `duration` 文3 | 数値の場合は3〜15秒 | `gemini_omni_flash_1.2` | 宣言 `duration` |
| `promptText` 文1 | 出力を記述する文字列 | `hailuo3_highspeed`、`hailuo3_lite` | 宣言 `promptText` |
| `resolution` 文1 | 出力の解像度を指定する | `hailuo3_highspeed`、`hailuo3_lite`、`pixverse_v7` | 宣言 `resolution` |
| `referenceVideos.items.uri` 文1 | MP4 または MOV、2〜15秒、22〜62 fps | `hailuo3_highspeed`、`hailuo3_lite` | 規則 `reference_video_formats`（`test_runway_video_enforces_model_specific_input_formats`）。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要）。代表例は `text_to_video/pixverse_v7` |
| `referenceVideos.items.uri` 文2 | 境界に近いフレームレートは24〜60 fpsへ正規化する | `hailuo3_highspeed`、`hailuo3_lite` | 送信前は判定外（生成後の結果で決まる） |
| `ratio` 文2 | 480pと720pを選べる | `seedance2_5_flash` | 宣言 `ratio` |
| `referenceAudio` 文2 | 音声合計は30秒未満 | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 送信前は判定外（実際の尺が必要） |
| `promptText` 文1 | 出力を記述する文 | `happywan`、`happywan_prime` | 宣言 `promptText` |
| `promptText` 文2 | 参照は種類別に追加順の番号で呼ぶ | `happywan`、`happywan_prime` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| `ratio` 文1 | 幅と高さ、または480p・720p・1080pの自動比率を指定する | `happywan` | 宣言 `ratio` |
| `referenceVideos` 文1 | 任意の参照動画は各2〜45秒 | `happywan`、`happywan_prime` | 宣言 `referenceVideos`。送信前は判定外（実際の尺が必要） |
| `referenceVideos` 文2 | 動画の合計は45秒まで | `happywan`、`happywan_prime` | 送信前は判定外（実際の尺が必要） |
| `referenceAudio` 文1 | 任意の参照音声は各2〜45秒 | `happywan`、`happywan_prime` | 宣言 `referenceAudio`。送信前は判定外（実際の尺が必要） |
| `referenceAudio` 文2 | 音声の合計は45秒まで | `happywan`、`happywan_prime` | 送信前は判定外（実際の尺が必要） |
| `ratio` 文1 | 幅と高さまたは480p・720p・1080p（既定）・4Kの自動比率 | `happywan_prime` | 宣言 `ratio` |
| `dynamicRange` 文1 | 動画のダイナミックレンジを選ぶ | `happywan_prime` | 宣言 `dynamicRange` |
| `dynamicRange` 文2 | 既定は sdr | `happywan_prime` | 送信前は判定外（省略した値を Runway が決める） |
| `dynamicRange` 文3 | hdr には4Kが必要 | `happywan_prime` | 規則 `happywan_prime_hdr`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `dynamicRange` 文4 | 4K は SDR と HDR の両方で10ビット HEVC MP4 | `happywan_prime` | 送信前は判定外（生成後の結果で決まる） |
| `duration` 文1 | 3〜45秒か auto。自動判定できなければ30秒 | `kling_4_5` | 宣言 `duration` |
| `draft` 文1 | draft で1080pの代わりに480pを出力する | `kling_4_5` | 宣言 `draft` |
| `draft` 文2 | 下書きの ID を text_to_video に渡し1080pにできる | `kling_4_5` | 宣言 `text_to_video/kling_4_5.draftTaskId`。テキスト生成先での再生成の規則 `kling45_draft`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `audio` 文1 | 音声を同時生成するかを指定する | `pixverse_v7` | 宣言 `audio` |
| `seed` 文1 | seed 省略時は無作為に選ぶ | `pixverse_v7` | 送信前は判定外（省略した値を Runway が決める） |
| `seed` 文2 | 同一の seed と入力でも結果が変わり得る | `pixverse_v7` | 送信前は判定外（生成後の結果で決まる） |
| `ratio` 文2 | 720p、1080p、4K を選べる | `seedance2_6` | 宣言 `ratio` |
| `POST` 文1 | テキストから動画を作る | この経路の全35組 | 宣言 `promptText` |
| `references` 文1 | 参照画像の配列は任意で9枚まで | `hailuo3`、`seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `references` |
| `promptText` 文1 | 空でない文字列を UTF-16 で2,500単位まで受け付ける | `happyhorse_1_0` | 規則 `happyhorse_prompt_length`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `promptText` 文1 | 空でない文字列を10,000文字まで受け付ける | `seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `promptText` |
| `promptText` 文1 | 空でない文で動画を説明する | `gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `promptText` |
| `resolution` 文2 | 参照画像付きの場合は最大720p | `grok_imagine_1_5` | テキスト生成の規則 `grok_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `references` 文1 | 参照画像の配列は任意 | `grok_imagine_1_5` | 宣言 `references` |
| `references` 文2 | 文中で画像を [Image 1] のように参照できる | `grok_imagine_1_5` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| `referenceAudio` 文2 | 音声には参照画像が必要で、各音声は3〜15秒 | `grok_imagine_1_5` | テキスト生成の規則 `grok_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`）。送信前は判定外（実際の尺が必要） |
| `referenceAudio.items` 文1 | 参照音声で出力を誘導できる | `grok_imagine_1_5` | 宣言 `referenceAudio.items` |
| `references` 文1 | 参照画像は任意で10枚まで | `seedance2_5_flash`、`wan3`、`wan3_prime` | 宣言 `references` |
| `audio` 文2 | 既定は true | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 送信前は判定外（省略した値を Runway が決める） |
| `ratio` 文3 | 既定は1280×720 | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 送信前は判定外（省略した値を Runway が決める） |
| `references` 文1 | 参照画像は任意で30枚まで | `seedance2_5`、`seedance2_6` | 宣言 `references` |
| `referenceVideos` 文2 | 参照動画は合計30秒まで | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 送信前は判定外（実際の尺が必要） |
| `draftTaskId` 文1 | 成功した下書きの ID で1080pか4Kの再生成を指定する | `seedance2_5` | 宣言 `draftTaskId`。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`）。送信前は判定外（既存タスクの所有者・状態・日時などが必要） |
| `draftTaskId` 文2 | 再生成時に追加できる設定は enhanceResolution と outputFormat のみ | `seedance2_5` | 規則 `seedance_draft`（`test_runway_video_rejects_documented_invalid_inputs`）。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`） |
| `enhanceResolution` 文1 | 再生成の解像度は1080pか4K | `seedance2_5` | 宣言 `enhanceResolution`。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`） |
| `enhanceResolution` 文2 | 既定は1080p | `seedance2_5` | 送信前は判定外（省略した値を Runway が決める） |
| `enhanceResolution` 文3 | enhanceResolution は draftTaskId と併用する。新規は ratio | `seedance2_5` | 規則 `seedance_draft`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `ratio` 文2 | 1080pは720pから拡大する | `grok_imagine_1_5_lite` | 送信前は判定外（生成後の結果で決まる） |
| `ratio` 文1 | 出力サイズを指定する | `kling_4` | 宣言 `ratio` |
| `ratio` 文2 | ピクセル寸法か720p、1080p、4Kの自動比率を指定する | `kling_4` | 宣言 `ratio`。実測で4K HDR も受理（`test_runway_kling_4_accepts_4k_hdr`） |
| `ratio` 文1 | 幅と高さ、または auto_720p | `kling_4_flash` | 宣言 `ratio` |
| `ratio` 文2 | 940×940、1460×624 は960×960、1464×628の別名 | `kling_4_flash` | 宣言 `ratio` |
| `references` 文1 | 参照画像は50枚まで | `happywan`、`happywan_prime` | 宣言 `references` |
| `ratio` 文1 | ピクセル寸法か480p・1080pの自動判定を指定し、判定不能なら16対9 | `kling_4_5` | 宣言 `ratio` |
| `ratio` 文2 | 480pは下書きになり、既定の比率は1920×1080 | `kling_4_5` | 宣言 `ratio`。送信前は判定外（省略した値を Runway が決める） |
| `draftTaskId` 文1 | 成功した下書きの ID を指定して1080pへ再生成する | `kling_4_5` | 宣言 `draftTaskId`。送信前は判定外（既存タスクの所有者・状態・日時などが必要） |
| `draftTaskId` 文2 | 下書きの設定を引き継ぐため、他の生成欄は併記不可 | `kling_4_5` | テキスト生成先での再生成の規則 `kling45_draft`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `promptText` 文2 | 文中の参照は @Image1、@Video1、@Audio1 または画像タグ | `pixverse_v7` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| `ratio` 文2 | auto には画像か動画の参照が1点以上必要 | `pixverse_v7` | 規則 `pixverse_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `references` 文1 | 参照画像は30枚まで | `pixverse_v7` | 宣言 `references` |
| `references` 文2 | 画像は @Image1 などの番号またはタグで指定できる | `pixverse_v7` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| `references.items.tag` 文1 | 画像には文中で @tag として使う識別名を付けられる | `muse_video_2`、`pixverse_v7` | 宣言 `references.items.tag` |
| `references.items.tag` 文2 | タグは英字で始まり、英数字と下線だけで3〜16文字 | `muse_video_2`、`pixverse_v7` | 宣言 `references.items.tag` |
| `referenceVideos` 文1 | 参照動画は任意の MP4/MOV、各3〜30秒、合計30秒以内 | `pixverse_v7` | 規則 `pixverse_text_formats`（`test_runway_video_enforces_model_specific_input_formats`）。送信前は判定外（実際の尺が必要） |
| `referenceVideos.items` 文1 | 動画を追加の参照に使う | `pixverse_v7` | 宣言 `referenceVideos.items` |
| `referenceAudio` 文1 | 参照音声は任意で各3〜30秒、合計30秒以内 | `pixverse_v7` | 宣言 `referenceAudio`。送信前は判定外（実際の尺が必要） |
| `referenceAudio` 文2 | 画像か動画の参照が1点以上必要 | `pixverse_v7` | 規則 `pixverse_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `referenceAudio.items` 文1 | 音声を追加の参照に使う | `pixverse_v7` | 宣言 `referenceAudio.items` |
| `promptText` 文1 | 空でない文で動画を説明する | `muse_video_2` | 宣言 `promptText` |
| `promptText` 文2 | 文中から画像を @tag で指定する。2026-12-25 の版は動画と音声の指し方を加えた | `muse_video_2` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| `promptText` 文3 | 必ず音声を生成する | `muse_video_2` | 送信前は判定外（生成後の結果で決まる） |
| `ratio` 文1 | 幅と高さで解像度を指定する | `muse_video_2` | 宣言 `ratio` |
| `duration` 文1 | 出力は4〜30秒 | `muse_video_2` | 宣言 `duration` |
| `references` 文1 | 参照画像は20枚まで | `muse_video_2` | 宣言 `references` |

### `/v1/video_to_video` の説明文

| 位置 | 制約の要旨 | モデル ID の末尾 | 扱い |
| --- | --- | --- | --- |
| `keyframes.items.anyOf[0].uri` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | `aleph2` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `keyframes.items.anyOf[1].uri` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | `aleph2` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[0]` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[1].items.uri` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.items.uri` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | `gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `promptImage.anyOf[0]` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | `kling_4` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `keyframes.items.anyOf[0].uri.anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | `aleph2` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `keyframes.items.anyOf[1].uri.anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | `aleph2` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[0].anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[1].items.uri.anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.items.uri.anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | `gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `promptImage.anyOf[0].anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | `kling_4` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `keyframes.items.anyOf[0].uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `aleph2` | 宣言 `UploadURI` |
| `keyframes.items.anyOf[1].uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `aleph2` | 宣言 `UploadURI` |
| `videoUri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `aleph2`、`gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`kling_4`、`kling_4_flash` | 宣言 `UploadURI` |
| `promptVideo.anyOf[1]` 文1 | Runway のアップロード URI を使える | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `UploadURI` |
| `references.anyOf[0].anyOf[1]` 文1 | Runway のアップロード URI を使える | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `UploadURI` |
| `references.anyOf[1].items.uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `UploadURI` |
| `references.items.uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `UploadURI` |
| `referenceVideos.items.uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `UploadURI` |
| `referenceAudio.items.uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `UploadURI` |
| `promptImage.anyOf[0].anyOf[1]` 文1 | Runway のアップロード URI を使える | `kling_4` | 宣言 `UploadURI` |
| `keyframes.items.anyOf[0].uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `aleph2` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `keyframes.items.anyOf[1].uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `aleph2` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `videoUri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `aleph2`、`gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`kling_4`、`kling_4_flash` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `promptVideo.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[0].anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[1].items.uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.items.uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `referenceVideos.items.uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `referenceAudio.items.uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `promptImage.anyOf[0].anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `kling_4` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `references.anyOf[1].items.position` 文1 | 画像の位置を指定する | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `references.anyOf[1].items.position` |
| `seed` 文1 | seed 省略時は無作為に選ぶ | `aleph2`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 送信前は判定外（省略した値を Runway が決める） |
| `seed` 文2 | 整数の seed を変えると同じ入力から別の結果を得られる | `aleph2`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `seed`。送信前は判定外（生成後の結果で決まる） |
| `seed` 文3 | 同じ入力と seed なら似た結果になる | `aleph2`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 送信前は判定外（生成後の結果で決まる） |
| `ratio` 文1 | 動画の解像度を指定する | `seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `ratio` |
| `duration` 文1 | 出力の長さを秒数で指定する | `hailuo3`、`happywan`、`happywan_prime`、`pixverse_v7` | 宣言 `duration` |
| `contentModeration` 文1 | 審査の設定をオブジェクトで指定する | `aleph2` | 宣言 `contentModeration` |
| `contentModeration.publicFigureThreshold` 文1 | low では著名人に関する審査を緩める | `aleph2` | 宣言 `contentModeration.publicFigureThreshold` |
| `outputFormat` 文1 | 出力コンテナまたは符号化方式を指定する | `aleph2` | 宣言 `outputFormat` |
| `outputFormat` 文2 | mp4 が既定で H.264 を出力する | `aleph2` | 宣言 `outputFormat`。送信前は判定外（省略した値を Runway が決める） |
| `outputFormat` 文3 | prores は ProRes の MOV を出力する | `aleph2` | 宣言 `outputFormat` |
| `proresProfile` 文1 | ProRes の種別を指定する | `aleph2` | 宣言 `proresProfile` |
| `audio` 文1 | 音声を生成するかどうかを指定する | `seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `audio` |
| `providerSettings.multiPrompt` 文1 | 複数ショットを区間の配列で指定する | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 動画編集は実測で400。規則 `kling_o3_edit_settings`（`test_runway_kling_o3_edits_reject_multi_prompt`）。代表例は `video_to_video/klingO3_standard` |
| `providerSettings.multiPrompt` 文2 | 区間ごとにプロンプトと秒数を指定する | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 動画編集は実測で400。規則 `kling_o3_edit_settings`（`test_runway_kling_o3_edits_reject_multi_prompt`）。代表例は `video_to_video/klingO3_standard` |
| `providerSettings.multiPrompt` 文3 | 区間の合計を3〜15秒にする | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 動画編集は実測で400。規則 `kling_o3_edit_settings`（`test_runway_kling_o3_edits_reject_multi_prompt`）。代表例は `video_to_video/klingO3_standard` |
| `providerSettings.multiPrompt` 文4 | intelligence のときは promptText が必要 | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `promptText` |
| `providerSettings.multiPrompt.items.prompt` 文1 | 各区間に文字列のプロンプトを指定する | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 動画編集は実測で400。規則 `kling_o3_edit_settings`（`test_runway_kling_o3_edits_reject_multi_prompt`）。代表例は `video_to_video/klingO3_standard` |
| `providerSettings.multiPrompt.items.duration` 文1 | 区間の長さは秒単位 | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 動画編集は実測で400。規則 `kling_o3_edit_settings`（`test_runway_kling_o3_edits_reject_multi_prompt`）。代表例は `video_to_video/klingO3_standard` |
| `providerSettings.shotType` 文1 | ショットの切り替え方を指定する | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings.shotType` |
| `providerSettings.shotType` 文2 | multiPrompt 指定時の既定は customize | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 動画編集は実測で400。規則 `kling_o3_edit_settings`（`test_runway_kling_o3_edits_reject_multi_prompt`）。代表例は `video_to_video/klingO3_standard` |
| `promptText` 文1 | 出力の内容を文字列で指定する | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `promptText` |
| `references.anyOf[1]` 文1 | 画像オブジェクトの配列を渡す | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `references.anyOf[1]` |
| `references.anyOf[1]` 文2 | first と last はキーフレーム。参照画像では位置を省く | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `references.anyOf[1]` |
| `references.anyOf[1]` 文3 | キーフレームと位置のない参照画像の混在は禁止 | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 規則 `_check_image_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/klingO3_pro` |
| `references.anyOf[1].items.position` 文2 | first と last は先頭と末尾を表す | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `references.anyOf[1].items.position` |
| `references.anyOf[1].items.position` 文3 | 参照画像の位置は省略する | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `references.anyOf[1].items.position` |
| `promptText` 文1 | 空でない文字列で出力を説明する | `hailuo3`、`pixverse_v7` | 宣言 `promptText` |
| `resolution` 文1 | 出力解像度を指定する | `hailuo3` | 宣言 `resolution` |
| `resolution` 文2 | 768p と 2K を選べる | `hailuo3` | 宣言 `resolution` |
| `ratio` 文1 | 出力の縦横比を選ぶ | `hailuo3` | 宣言 `ratio` |
| `ratio` 文2 | adaptive は画像か動画がある場合のみ。テキスト単独では具体的な比率が必要 | `hailuo3` | 宣言 `promptVideo` |
| `referenceAudio` 文1 | 音声参照の配列は任意 | `hailuo3`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `referenceAudio` |
| `referenceAudio` 文2 | 参照音声には文が必要で、合計15秒以内 | `hailuo3` | 宣言 `promptText`。送信前は判定外（実際の尺が必要） |
| `referenceAudio.items` 文1 | 音声を補助入力として使用する | `hailuo3`、`happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `referenceAudio.items` |
| `referenceAudio.items.uri` 文1 | 音声を HTTPS、Runway、data URI で指定する | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `referenceAudio.items.uri.anyOf[0]` 文1 | 音声は HTTPS、アップロード URI または5 MBまでの base64 data URI | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `duration` 文1 | 出力動画の長さは秒単位 | `kling_4_flash` | 宣言 `duration` |
| `duration` 文3 | 既定は5秒 | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 送信前は判定外（省略した値を Runway が決める） |
| `promptText` 文1 | 任意の文を10,000文字まで受け付ける | `seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `promptText` |
| `bitrate` 文1 | 出力ビットレートを選択する | `seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `bitrate` |
| `bitrate` 文2 | high では容量と細部の再現性が増す | `seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `bitrate` |
| `bitrate` 文3 | 既定は standard | `seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `bitrate` |
| `duration` 文1 | 秒数または自動決定の auto を指定する | `seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `duration` |
| `referenceAudio` 文2 | 音声の合計は15秒まで | `seedance2`、`seedance2_fast`、`seedance2_mini` | 送信前は判定外（実際の尺が必要） |
| `ratio` 文2 | 出力は480pと720pのみ | `seedance2_fast` | 宣言 `ratio` |
| `ratio` 文2 | 出力は480pと720pのみ | `seedance2_mini` | 宣言 `ratio` |
| `audio` 文1 | 動画に音声を付けるか指定する | `happywan`、`happywan_prime` | 宣言 `audio` |
| `referenceVideos` 文1 | 参照動画の配列は任意 | `hailuo3`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `referenceVideos` |
| `referenceVideos` 文2 | 参照動画の合計は15秒まで | `hailuo3`、`seedance2`、`seedance2_fast`、`seedance2_mini` | 送信前は判定外（実際の尺が必要） |
| `referenceVideos.items` 文1 | 追加の映像を参照に使う | `hailuo3`、`happywan`、`happywan_prime`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `referenceVideos.items` |
| `referenceVideos.items.uri` 文1 | 動画を HTTPS、Runway、data URI で指定する | `hailuo3`、`happywan`、`happywan_prime`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `videoUri` 文1 | 動画を HTTPS、Runway、data URI で指定する | `kling_4_flash` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `videoUri.anyOf[0]` 文1 | 動画は HTTPS、アップロード URI または5 MBまでの base64 data URI | `aleph2`、`gemini_omni_flash`、`gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`kling_4`、`kling_4_flash` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `promptVideo.anyOf[0]` 文1 | 動画は HTTPS、アップロード URI または5 MBまでの base64 data URI | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`klingO3_4k`、`klingO3_pro`、`klingO3_standard`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `referenceVideos.items.uri.anyOf[0]` 文1 | 動画は HTTPS、アップロード URI または5 MBまでの base64 data URI | `hailuo3`、`hailuo3_highspeed`、`hailuo3_lite`、`happywan`、`happywan_prime`、`kling_4_flash`、`pixverse_v7`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `ratio` 文1 | 出力の解像度と比率を指定する | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `ratio` |
| `duration` 文4 | auto なら長さはモデルが選ぶ | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `duration` |
| `promptText` 文1 | 説明文は任意で15,000文字まで | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 宣言 `promptText` |
| `outputFormat` 文1 | 出力コンテナを指定する | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 宣言 `outputFormat` |
| `outputFormat` 文2 | mov は色の精度を保つ | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 宣言 `outputFormat` |
| `outputFormat` 文3 | 既定は mp4 | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 送信前は判定外（省略した値を Runway が決める） |
| `outputFormat` 文4 | 下書きは MP4 限定、再生成は MP4 と MOV が可能 | `seedance2_5` | 規則 `seedance_preview_format`（`test_runway_video_rejects_documented_invalid_inputs`）。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`）。代表例は `text_to_video/seedance2_5` |
| `ratio` 文2 | 480p、720p、1080p、4K を選べる | `seedance2_5` | 宣言 `ratio` |
| `draft` 文1 | draft で480pの下書きを生成する | `seedance2_5` | 宣言 `draft` |
| `draft` 文2 | 返された ID を text_to_video に渡し1080pか4Kに再生成できる | `seedance2_5` | 宣言 `text_to_video/seedance2_5.draftTaskId`。実測で4K MOV を生成（`test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov`） |
| `draft` 文3 | 作成から14日以内に再生成する | `seedance2_5` | 送信前は判定外（既存タスクの所有者・状態・日時などが必要） |
| `draft` 文4 | 既定は false | `seedance2_5` | 送信前は判定外（省略した値を Runway が決める） |
| `hdr` 文4 | 既定は false | `kling_4` | 送信前は判定外（省略した値を Runway が決める） |
| `promptText` 文1 | 映像の説明を文字列で渡す | `kling_4_flash` | 宣言 `promptText` |
| `references` 文1 | 人物・物・スタイルの参照画像を指定する | `kling_4` | 宣言 `references` |
| `references` 文2 | フレームと参照画像は合計10枚以内 | `kling_4` | 規則 `kling4_frames`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/kling_4` |
| `hdr` 文1 | 10ビット HDR 出力を選べる | `kling_4` | 宣言 `hdr` |
| `hdr` 文2 | HDR は1080pか4Kのみ | `kling_4` | 規則 `kling_hdr`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/kling_4` |
| `promptText` 文1 | 出力を記述する文字列 | `hailuo3_highspeed`、`hailuo3_lite` | 宣言 `promptText` |
| `resolution` 文1 | 出力の解像度を指定する | `hailuo3_highspeed`、`hailuo3_lite`、`pixverse_v7` | 宣言 `resolution` |
| `promptVideo` 文1 | MP4 または MOV、2〜15秒、22〜62 fps | `hailuo3_highspeed`、`hailuo3_lite` | 規則 `hailuo_edit_formats`（`test_runway_video_enforces_model_specific_input_formats`）。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要）。代表例は `video_to_video/hailuo3_highspeed` |
| `referenceVideos.items.uri` 文1 | MP4 または MOV、2〜15秒、22〜62 fps | `hailuo3_highspeed`、`hailuo3_lite` | 規則 `reference_video_formats`（`test_runway_video_enforces_model_specific_input_formats`）。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要）。代表例は `text_to_video/pixverse_v7` |
| `promptVideo` 文2 | 境界に近いフレームレートは24〜60 fpsへ正規化する | `hailuo3_highspeed`、`hailuo3_lite` | 送信前は判定外（生成後の結果で決まる） |
| `referenceVideos.items.uri` 文2 | 境界に近いフレームレートは24〜60 fpsへ正規化する | `hailuo3_highspeed`、`hailuo3_lite` | 送信前は判定外（生成後の結果で決まる） |
| `ratio` 文2 | 480pと720pを選べる | `seedance2_5_flash` | 宣言 `ratio` |
| `referenceAudio` 文2 | 音声合計は30秒未満 | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 送信前は判定外（実際の尺が必要） |
| `promptText` 文1 | 出力を記述する文 | `happywan`、`happywan_prime` | 宣言 `promptText` |
| `promptText` 文2 | 参照は種類別に追加順の番号で呼ぶ | `happywan`、`happywan_prime` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| `ratio` 文1 | 幅と高さ、または480p・720p・1080pの自動比率を指定する | `happywan` | 宣言 `ratio` |
| `referenceVideos` 文1 | 任意の参照動画は各2〜45秒 | `happywan`、`happywan_prime` | 宣言 `referenceVideos`。送信前は判定外（実際の尺が必要） |
| `referenceVideos` 文2 | 動画の合計は45秒まで | `happywan`、`happywan_prime` | 送信前は判定外（実際の尺が必要） |
| `referenceAudio` 文1 | 任意の参照音声は各2〜45秒 | `happywan`、`happywan_prime` | 宣言 `referenceAudio`。送信前は判定外（実際の尺が必要） |
| `referenceAudio` 文2 | 音声の合計は45秒まで | `happywan`、`happywan_prime` | 送信前は判定外（実際の尺が必要） |
| `ratio` 文1 | 幅と高さまたは480p・720p・1080p（既定）・4Kの自動比率 | `happywan_prime` | 宣言 `ratio` |
| `dynamicRange` 文1 | 動画のダイナミックレンジを選ぶ | `happywan_prime` | 宣言 `dynamicRange` |
| `dynamicRange` 文2 | 既定は sdr | `happywan_prime` | 送信前は判定外（省略した値を Runway が決める） |
| `dynamicRange` 文3 | hdr には4Kが必要 | `happywan_prime` | 規則 `happywan_prime_hdr`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/happywan_prime` |
| `dynamicRange` 文4 | 4K は SDR と HDR の両方で10ビット HEVC MP4 | `happywan_prime` | 送信前は判定外（生成後の結果で決まる） |
| `audio` 文1 | 音声を同時生成するかを指定する | `pixverse_v7` | 宣言 `audio` |
| `seed` 文1 | seed 省略時は無作為に選ぶ | `pixverse_v7` | 送信前は判定外（省略した値を Runway が決める） |
| `seed` 文2 | 同一の seed と入力でも結果が変わり得る | `pixverse_v7` | 送信前は判定外（生成後の結果で決まる） |
| `ratio` 文2 | 720p、1080p、4K を選べる | `seedance2_6` | 宣言 `ratio` |
| `references` 文1 | 参照画像の配列は任意で9枚まで | `hailuo3`、`seedance2`、`seedance2_fast`、`seedance2_mini` | 宣言 `references` |
| `references` 文1 | 参照画像は任意で10枚まで | `seedance2_5_flash` | 宣言 `references` |
| `references` 文1 | 参照画像は任意で30枚まで | `seedance2_5`、`seedance2_6` | 宣言 `references` |
| `referenceVideos` 文2 | 参照動画は合計30秒まで | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 送信前は判定外（実際の尺が必要） |
| `ratio` 文1 | 出力サイズを指定する | `kling_4` | 宣言 `ratio` |
| `ratio` 文2 | ピクセル寸法か720p、1080p、4Kの自動比率を指定する | `kling_4` | 宣言 `ratio`。実測で4K HDR も受理（`test_runway_kling_4_accepts_4k_hdr`） |
| `ratio` 文1 | 幅と高さ、または auto_720p | `kling_4_flash` | 宣言 `ratio` |
| `ratio` 文2 | 940×940、1460×624 は960×960、1464×628の別名 | `kling_4_flash` | 宣言 `ratio` |
| `references` 文1 | 参照画像は50枚まで | `happywan`、`happywan_prime` | 宣言 `references` |
| `promptText` 文2 | 文中の参照は @Image1、@Video1、@Audio1 または画像タグ | `pixverse_v7` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| `references` 文1 | 参照画像は30枚まで | `pixverse_v7` | 宣言 `references` |
| `references` 文2 | 画像は @Image1 などの番号またはタグで指定できる | `pixverse_v7` | 送信前は判定外（自由記述の指示で構文の指定がない） |
| `references.items.tag` 文1 | 画像には文中で @tag として使う識別名を付けられる | `pixverse_v7` | 宣言 `references.items.tag` |
| `references.items.tag` 文2 | タグは英字で始まり、英数字と下線だけで3〜16文字 | `pixverse_v7` | 宣言 `references.items.tag` |
| `referenceVideos` 文1 | 参照動画は任意の MP4/MOV、各3〜30秒、合計30秒以内 | `pixverse_v7` | 規則 `pixverse_edit_formats`（`test_runway_pixverse_edit_formats`）。送信前は判定外（実際の尺が必要） |
| `referenceVideos.items` 文1 | 動画を追加の参照に使う | `pixverse_v7` | 宣言 `referenceVideos.items` |
| `referenceAudio` 文1 | 参照音声は任意で各3〜30秒、合計30秒以内 | `pixverse_v7` | 宣言 `referenceAudio`。送信前は判定外（実際の尺が必要） |
| `referenceAudio` 文2 | 画像か動画の参照が1点以上必要 | `pixverse_v7` | 動画入力では宣言で必須の `promptVideo` が条件を満たす。視覚参照を欠く場合の規則 `pixverse_visual_references`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `text_to_video/pixverse_v7` |
| `referenceAudio.items` 文1 | 音声を追加の参照に使う | `pixverse_v7` | 宣言 `referenceAudio.items` |
| `POST` 文1 | 動画を入力して動画を生成する | この経路の全21組 | 宣言 `videoUri/promptVideo` |
| `promptText` 文1 | 説明文は任意。指定する場合は空文字不可 | `aleph2` | 宣言 `promptText` |
| `keyframes` 文1 | 動画中の時刻に対応する画像を渡す | `aleph2` | 宣言 `keyframes.items.anyOf`。規則 `aleph_keyframes`、`_check_aleph_duration`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_aleph_relative_keyframe_windows`） |
| `keyframes` 文2 | キーフレームは5枚まで | `aleph2` | 宣言 `keyframes` |
| `keyframes.items.anyOf[0].seconds` 文1 | 先頭からの絶対時刻を秒で指定する | `aleph2` | 宣言 `KeyframeSeconds.seconds`。規則 `aleph_keyframes`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `keyframes.items.anyOf[0].range` 文1 | 編集区間は任意 | `aleph2` | 宣言 `keyframes.items.anyOf[0].range` |
| `keyframes.items.anyOf[1].range` 文1 | 編集区間は任意 | `aleph2` | 宣言 `keyframes.items.anyOf[1].range` |
| `keyframes.items.anyOf[0].range` 文2 | 編集区間を指定するときはフレーム時刻がその中に入ること | `aleph2` | 規則 `aleph_keyframes`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `keyframes.items.anyOf[1].range` 文2 | 編集区間を指定するときはフレーム時刻がその中に入ること | `aleph2` | 規則 `aleph_keyframes`、`_check_aleph_duration`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_aleph_relative_keyframe_windows`）。送信前は判定外（成立可能な組での最終的な時刻は実際の尺に依存） |
| `keyframes.items.anyOf[0].range` 文3 | 全要素に区間を指定するか、全要素で省略する | `aleph2` | 規則 `aleph_keyframes`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `keyframes.items.anyOf[1].range` 文3 | 全要素に区間を指定するか、全要素で省略する | `aleph2` | 規則 `aleph_keyframes`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `keyframes.items.anyOf[0].range.start_seconds` 文1 | 開始は先頭からの整数秒 | `aleph2` | 宣言 `TimeRange.start_seconds`。規則 `aleph_keyframes`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `keyframes.items.anyOf[1].range.start_seconds` 文1 | 開始は先頭からの整数秒 | `aleph2` | 宣言 `TimeRange.start_seconds`。規則 `aleph_keyframes`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `keyframes.items.anyOf[0].range.end_seconds` 文1 | 終了は先頭からの整数秒で、区間に含めない | `aleph2` | 宣言 `TimeRange.end_seconds`。規則 `aleph_keyframes`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `keyframes.items.anyOf[1].range.end_seconds` 文1 | 終了は先頭からの整数秒で、区間に含めない | `aleph2` | 宣言 `TimeRange.end_seconds`。規則 `aleph_keyframes`、`_check_aleph_duration`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_aleph_relative_keyframe_windows`） |
| `keyframes.items.anyOf[1].at` 文1 | 入力動画長に対する0〜1の割合で時刻を指定する | `aleph2` | 宣言 `KeyframeFraction.at`。規則 `aleph_keyframes`、`_check_aleph_duration`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_aleph_relative_keyframe_windows`） |
| `videoUri` 文1 | 編集対象の動画を渡す | `aleph2`、`gemini_omni_flash` | 宣言 `videoUri` |
| `promptVideo` 文1 | 編集対象の動画を渡す | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `promptVideo` |
| `videoUri` 文2 | 入力動画は30秒まで | `aleph2` | 送信前は判定外（実際の尺が必要） |
| `targetAspectRatio` 文1 | 拡張後の比率を選ぶ | `aleph2` | 宣言 `targetAspectRatio` |
| `targetAspectRatio` 文2 | 入力動画と画像には事前に余白を足す | `aleph2` | 送信前は判定外（生成後の結果で決まる） |
| `outputFormat` 文4 | png_sequence は PNG の ZIP を出力する | `aleph2` | 宣言 `outputFormat` |
| `outputFormat` 文5 | sdr_rec709_10bit は10ビット HEVC MP4 | `aleph2` | 宣言 `outputFormat` |
| `proresProfile` 文2 | prores のときだけ指定できる | `aleph2` | 規則 `aleph_prores_format`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `proresProfile` 文3 | 既定は4444 | `aleph2` | 送信前は判定外（省略した値を Runway が決める） |
| `proresProfile` 文4 | 4444 と 4444 XQ でも透過なし | `aleph2` | 送信前は判定外（生成後の結果で決まる） |
| `providerSettings` 文1 | ショットや編集の設定を指定する | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings`。動画編集は実測で400。規則 `kling_o3_edit_settings`（`test_runway_kling_o3_edits_reject_multi_prompt`）。代表例は `video_to_video/klingO3_standard` |
| `providerSettings.keepOriginalSound` 文1 | 元音声を残すか選ぶ | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings.keepOriginalSound` |
| `providerSettings.keepOriginalSound` 文2 | 元音声の設定は動画編集でのみ使える | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings.keepOriginalSound` |
| `providerSettings.keepOriginalSound` 文3 | 既定は true | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 宣言 `providerSettings.keepOriginalSound` |
| `promptVideo` 文2 | 入力は10秒以内、幅と高さは各720〜3840 px | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| `references` 文1 | 参照画像は任意で4枚まで | `klingO3_4k`、`klingO3_pro`、`klingO3_standard` | 規則 `kling_o3_references`（`test_runway_kling_o3_edit_reference_limit`、`test_runway_kling_o3_accepts_single_reference_image`）。代表例は `video_to_video/klingO3_standard` |
| `promptVideo` 文1 | 入力動画を参照として指定する | `hailuo3`、`seedance2`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6`、`seedance2_fast`、`seedance2_mini` | 宣言 `promptVideo` |
| `promptVideo` 文2 | 追加動画があれば入力込みで合計15秒まで | `hailuo3`、`seedance2`、`seedance2_fast`、`seedance2_mini` | 送信前は判定外（実際の尺が必要） |
| `videoUri` 文2 | 出力は720pで縦横方向は入力に従う | `gemini_omni_flash` | 送信前は判定外（生成後の結果で決まる） |
| `videoUri` 文3 | 出力は入力と同じ長さで最大10秒 | `gemini_omni_flash` | 送信前は判定外（生成後の結果で決まる） |
| `videoUri` 文4 | 入力は10秒以内 | `gemini_omni_flash` | 送信前は判定外（実際の尺が必要） |
| `promptText` 文1 | 空でない文で編集を指定する | `gemini_omni_flash` | 宣言 `promptText` |
| `references` 文1 | 編集用の参照画像は任意 | `gemini_omni_flash` | 宣言 `references` |
| `videoUri` 文1 | 参照・延長・編集の入力動画を指定する | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `videoUri` |
| `videoUri` 文2 | 参照と編集は10秒まで、延長は30秒まで | `gemini_omni_flash_1.1` | 送信前は判定外（実際の尺が必要） |
| `promptText` 文1 | 出力や延長を空でない文で記述する | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `promptText` |
| `mode` 文1 | 入力動画の使い方を指定する | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2`、`happywan`、`happywan_prime`、`seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 宣言 `mode` |
| `mode` 文2 | reference は参照、extend は延長、edit は編集 | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `mode` |
| `duration` 文1 | 長さを秒単位で指定する | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `duration` |
| `duration` 文2 | 参照時は出力の長さを表す | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `duration` |
| `duration` 文3 | 延長時は追加部分の長さを表す | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `duration` |
| `references` 文1 | 出力のための画像参照は任意 | `gemini_omni_flash_1.1`、`gemini_omni_flash_1.2` | 宣言 `references` |
| `promptVideo` 文2 | 追加動画があれば入力込みで合計30秒まで | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 送信前は判定外（実際の尺が必要） |
| `mode` 文2 | 既定の reference では duration と ratio が使用可能 | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 宣言 `mode,duration,ratio` |
| `mode` 文3 | extend は promptText が必須で比率を保ち、ratio は不可 | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 動画入力の規則 `seedance_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `video_to_video/seedance2_5`、`video_to_video/seedance2_6` |
| `mode` 文4 | edit は promptText と duration=auto が必須で ratio は不可 | `seedance2_5`、`seedance2_5_flash`、`seedance2_6` | 動画入力の規則 `seedance_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_seedance_edit_prompt`、`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/seedance2_5`、`video_to_video/seedance2_5_flash` |
| `videoUri` 文1 | 編集対象の動画を渡す | `kling_4` | 宣言 `videoUri` |
| `promptText` 文1 | 文で編集内容を指定する | `kling_4` | 宣言 `promptText` |
| `duration` 文1 | 編集後の秒数を指定する | `kling_4` | 実測で3秒指定を受理（`test_runway_kling_4_edit_accepts_duration`） |
| `promptImage` 文1 | 先頭・中間・末尾画像は任意 | `kling_4` | 規則 `kling4_frames`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/kling_4` |
| `promptImage` 文2 | 中間と末尾は先頭なしでも指定できる | `kling_4` | 規則 `kling4_frames`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/kling_4` |
| `promptImage.anyOf[1]` 文1 | 先頭・末尾は任意で中間は8枚まで | `kling_4` | 規則 `kling4_frames`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `image_to_video/kling_4` |
| `referenceVideos` 文1 | 参照動画は4本、合計30秒まで | `kling_4` | 宣言 `referenceVideos`。送信前は判定外（実際の尺が必要） |
| `resolution` 文1 | 編集・延長で解像度を指定する | `gemini_omni_flash_1.2` | 規則 `gemini_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_video_edit_fixed_ratio`） |
| `resolution` 文2 | 参照時は resolution の代わりに ratio を指定する | `gemini_omni_flash_1.2` | 規則 `gemini_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `promptVideo` 文1 | 入力動画は2〜45秒 | `happywan`、`happywan_prime` | 送信前は判定外（実際の尺が必要） |
| `promptVideo` 文2 | reference の入力と参照動画は合計45秒まで | `happywan`、`happywan_prime` | 送信前は判定外（実際の尺が必要） |
| `mode` 文2 | 既定の reference では入力と他の参照を使える | `happywan`、`happywan_prime` | 宣言 `mode` |
| `mode` 文3 | edit では構図と尺を維持し duration を省略、ratio は品質だけ指定 | `happywan`、`happywan_prime` | 動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/happywan` |
| `mode` 文4 | extend は追加秒数を指定でき、構図を維持するため品質だけ指定し他の参照は不可 | `happywan`、`happywan_prime` | 動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_happywan_extend_references`）。代表例は `video_to_video/happywan`、`video_to_video/happywan_prime` |
| `duration` 文2 | edit で duration は指定不可 | `happywan`、`happywan_prime` | 動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `video_to_video/happywan` |
| `ratio` 文2 | edit と extend では480p・720p・1080pの自動比率のみ | `happywan` | 動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_video_edit_fixed_ratio`）。代表例は `video_to_video/happywan`、`video_to_video/happywan_prime` |
| `references` 文3 | extend で参照は使えない | `happywan`、`happywan_prime` | 動画入力の規則 `happywan_video_mode`（`test_runway_happywan_extend_references`）。両モデルで検証 |
| `referenceAudio` 文3 | extend で参照は使えない | `happywan`、`happywan_prime` | 動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`）。代表例は `video_to_video/happywan` |
| `referenceVideos` 文4 | 参照動画は reference の場合のみ | `happywan`、`happywan_prime` | 動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_happywan_extend_references`）。代表例は `video_to_video/happywan` |
| `ratio` 文2 | edit と extend では自動比率のみ | `happywan_prime` | 動画入力の規則 `happywan_video_mode`（`test_runway_video_rejects_documented_invalid_inputs`、`test_runway_video_edit_fixed_ratio`） |
| `promptVideo` 文1 | 主動画は MP4/MOV、3〜30秒 | `pixverse_v7` | 規則 `pixverse_edit_formats`（`test_runway_pixverse_edit_formats`）。送信前は判定外（実際の尺が必要） |
| `promptVideo` 文2 | 主動画と追加動画は合計30秒まで | `pixverse_v7` | 送信前は判定外（実際の尺が必要） |
| `ratio` 文1 | 比率を指定するか、参照から決める auto を使う | `pixverse_v7` | 宣言 `ratio` |

### `/v1/character_performance` の説明文

| 位置 | 制約の要旨 | モデル ID の末尾 | 扱い |
| --- | --- | --- | --- |
| `character.oneOf[0].uri` 文1 | 画像を HTTPS、Runway、data URI のいずれかで渡す | `act_two` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `character.oneOf[0].uri.anyOf[0]` 文1 | 画像は HTTPS、アップロード URI または5 MBまでの base64 data URI | `act_two` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `character.oneOf[0].uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `act_two` | 宣言 `UploadURI` |
| `character.oneOf[1].uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `act_two` | 宣言 `UploadURI` |
| `reference.oneOf[0].uri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `act_two` | 宣言 `UploadURI` |
| `character.oneOf[0].uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `act_two` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `character.oneOf[1].uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `act_two` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `reference.oneOf[0].uri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `act_two` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `seed` 文1 | seed 省略時は無作為に選ぶ | `act_two` | 送信前は判定外（省略した値を Runway が決める） |
| `seed` 文2 | 整数の seed を変えると同じ入力から別の結果を得られる | `act_two` | 宣言 `seed`。送信前は判定外（生成後の結果で決まる） |
| `seed` 文3 | 同じ入力と seed なら似た結果になる | `act_two` | 送信前は判定外（生成後の結果で決まる） |
| `ratio` 文1 | 動画の解像度を指定する | `act_two` | 宣言 `ratio` |
| `contentModeration` 文1 | 審査の設定をオブジェクトで指定する | `act_two` | 宣言 `contentModeration` |
| `contentModeration.publicFigureThreshold` 文1 | low では著名人に関する審査を緩める | `act_two` | 宣言 `contentModeration.publicFigureThreshold` |
| `character.oneOf[1].uri` 文1 | 動画を HTTPS、Runway、data URI で指定する | `act_two` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `character.oneOf[1].uri.anyOf[0]` 文1 | 動画は HTTPS、アップロード URI または5 MBまでの base64 data URI | `act_two` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `reference.oneOf[0].uri.anyOf[0]` 文1 | 動画は HTTPS、アップロード URI または5 MBまでの base64 data URI | `act_two` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `POST` 文1 | 参照動画で人物の表情と動きを指定する | `act_two` | 宣言 `character,reference` |
| `character` 文1 | 操作する人物を指定する | `act_two` | 宣言 `character` |
| `character` 文2 | 動画か画像の一方を指定する | `act_two` | 宣言 `character` |
| `character` 文3 | 顔が認識でき、画面内に収まること | `act_two` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| `character.oneOf[0]` 文1 | 人物の静止画を渡せる | `act_two` | 宣言 `character.oneOf[0]` |
| `character.oneOf[0]` 文2 | 静止した背景のまま参照の動きを反映する | `act_two` | 送信前は判定外（生成後の結果で決まる） |
| `character.oneOf[1]` 文1 | 人物の動画を渡せる | `act_two` | 宣言 `character.oneOf[1]` |
| `character.oneOf[1]` 文2 | 背景の動きと一部の元の動作を残す | `act_two` | 送信前は判定外（生成後の結果で決まる） |
| `reference` 文1 | 演技の参照動画を指定する | `act_two` | 宣言 `reference` |
| `reference.oneOf[0]` 文1 | 人物が意図した動きをする動画を渡す | `act_two` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| `reference.oneOf[0].uri` 文1 | 人物が意図した動きをする動画を渡す | `act_two` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| `reference.oneOf[0]` 文2 | 参照動画は3〜30秒 | `act_two` | 送信前は判定外（実際の尺が必要） |
| `reference.oneOf[0].uri` 文2 | 参照動画は3〜30秒 | `act_two` | 送信前は判定外（実際の尺が必要） |
| `bodyControl` 文1 | 身体を制御するか真偽値で指定する | `act_two` | 宣言 `bodyControl` |
| `bodyControl` 文2 | 有効時は表情に加えて身振りも反映する | `act_two` | 送信前は判定外（生成後の結果で決まる） |
| `expressionIntensity` 文1 | 1〜5の整数 | `act_two` | 宣言 `expressionIntensity` |
| `expressionIntensity` 文2 | 大きな値ほど表情が強くなる | `act_two` | 送信前は判定外（生成後の結果で決まる） |

### `/v1/video_upscale` の説明文

| 位置 | 制約の要旨 | モデル ID の末尾 | 扱い |
| --- | --- | --- | --- |
| `videoUri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `enhance_frame_rate`、`magnific_video_upscaler_creative` | 宣言 `UploadURI` |
| `videoUri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `enhance_frame_rate`、`magnific_video_upscaler_creative` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `videoUri.anyOf[0]` 文1 | 動画は HTTPS、アップロード URI または5 MBまでの base64 data URI | `enhance_frame_rate`、`magnific_video_upscaler_creative` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `POST` 文1 | 入力動画を拡大・変換する | `enhance_frame_rate`、`magnific_video_upscaler_creative` | 宣言 `videoUri` |
| `POST` 文2 | model で処理を選択する | `enhance_frame_rate`、`magnific_video_upscaler_creative` | 宣言 `model` |
| `videoUri` 文1 | 拡大する動画を渡す | `magnific_video_upscaler_creative` | 宣言 `videoUri` |
| `videoUri` 文3 | 最長30秒 | `magnific_video_upscaler_creative` | 送信前は判定外（実際の尺が必要） |
| `resolution` 文1 | 出力は720p〜4K | `magnific_video_upscaler_creative` | 宣言 `resolution` |
| `resolution` 文2 | 既定は2K | `magnific_video_upscaler_creative` | 送信前は判定外（省略した値を Runway が決める） |
| `creativity` 文1 | 細部の追加を0〜100で指定する | `magnific_video_upscaler_creative` | 宣言 `creativity` |
| `sharpen` 文1 | シャープネスの強度は0〜100 | `magnific_video_upscaler_creative` | 宣言 `sharpen` |
| `smartGrain` 文1 | 粒状感の強度は0〜100 | `magnific_video_upscaler_creative` | 宣言 `smartGrain` |
| `flavor` 文1 | vivid または natural | `magnific_video_upscaler_creative` | 宣言 `flavor` |
| `fpsBoost` 文1 | 出力フレームレートを上げるか指定する | `magnific_video_upscaler_creative` | 宣言 `fpsBoost` |
| `videoUri` 文1 | 変換対象の動画を渡す | `enhance_frame_rate` | 宣言 `videoUri` |
| `videoUri` 文3 | 最長300秒 | `enhance_frame_rate` | 送信前は判定外（実際の尺が必要） |
| `targetFramerate` 文1 | 出力フレームレートを指定する | `enhance_frame_rate` | 宣言 `targetFramerate` |

### `/v1/video_to_hdr` の説明文

| 位置 | 制約の要旨 | モデル ID の末尾 | 扱い |
| --- | --- | --- | --- |
| `videoUri.anyOf[1]` 文1 | Runway のアップロード URI を使える | `ruby` | 宣言 `UploadURI` |
| `videoUri.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `ruby` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `videoUri.anyOf[0]` 文1 | 動画は HTTPS、アップロード URI または5 MBまでの base64 data URI | `ruby` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `POST` 文1 | SDR 動画から HDR を生成する | `ruby` | 宣言 `videoUri`。送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| `POST` 文2 | 画素を再生成せず輝度と色を拡げる | `ruby` | 送信前は判定外（生成後の結果で決まる） |
| `POST` 文3 | 既定の hdr10、hlg、hdr_prores、EXR の各形式から選ぶ | `ruby` | 宣言 `outputFormat`。規則 `ruby_prores_format`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `videoUri` 文1 | SDR 動画を入力する | `ruby` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| `videoUri` 文2 | 30秒以内、各辺8,000 px以下、1フレーム16,777,216画素以下 | `ruby` | 送信前は判定外（媒体の内容・寸法・容量・形式・fps などが必要） |
| `outputFormat` 文1 | HDR の出力形式を選ぶ | `ruby` | 宣言 `outputFormat` |
| `outputFormat` 文2 | HDR10 は既定。HLG、ProRes、リニア EXR、ACEScg EXR を選択可能 | `ruby` | 宣言 `outputFormat`。規則 `ruby_prores_format`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `outputFormat` 文3 | EXR はフレーム、付属データと元の音声を ZIP で納品する | `ruby` | 送信前は判定外（生成後の結果で決まる） |
| `outputFormat` 文4 | 透過入力は EXR と ProRes 4444 でアルファを保つ | `ruby` | 送信前は判定外（生成後の結果で決まる） |
| `outputFormat` 文5 | HDR10 と HLG はアルファなし | `ruby` | 送信前は判定外（生成後の結果で決まる） |
| `proresProfile` 文1 | HDR ProRes の種別を選ぶ | `ruby` | 宣言 `proresProfile` |
| `proresProfile` 文2 | hdr_prores でのみ有効 | `ruby` | 規則 `ruby_prores_format`（`test_runway_video_rejects_documented_invalid_inputs`） |
| `proresProfile` 文3 | 既定は422 HQ | `ruby` | 送信前は判定外（省略した値を Runway が決める） |
| `proresProfile` 文4 | 透過入力の出力は指定にかかわらず4444になる | `ruby` | 送信前は判定外（生成後の結果で決まる） |

### `/v1/avatar_videos` の説明文

| 位置 | 制約の要旨 | モデル ID の末尾 | 扱い |
| --- | --- | --- | --- |
| `speech.oneOf[0].audio.anyOf[1]` 文1 | Runway のアップロード URI を使える | `gwm1_avatars` | 宣言 `UploadURI` |
| `speech.oneOf[0].audio.anyOf[2]` 文1 | 符号化した媒体の data URI は5 MBまで | `gwm1_avatars` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `speech.oneOf[0].audio` 文1 | 音声を HTTPS、Runway、data URI で指定する | `gwm1_avatars` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `speech.oneOf[0].audio.anyOf[0]` 文1 | 音声は HTTPS、アップロード URI または5 MBまでの base64 data URI | `gwm1_avatars` | 共通の URI 宣言と `_validate_uri`（`2550729`、`test_runway_reference_uri_submission`） |
| `POST` 文1 | 発話動画を非同期で生成する | `gwm1_avatars` | 宣言 `avatar,speech` |
| `POST` 文2 | speech.type は audio か text | `gwm1_avatars` | 宣言 `speech.oneOf` |
| `model` 文1 | アバター動画のモデルを指定する | `gwm1_avatars` | 宣言 `model` |
| `avatar` 文1 | アバターの設定を指定する | `gwm1_avatars` | 宣言 `avatar` |
| `avatar.oneOf[0]` 文1 | Runway のプリセットを選べる | `gwm1_avatars` | 宣言 `avatar.oneOf[0]` |
| `avatar.oneOf[0].presetId` 文1 | プリセットの ID を指定する | `gwm1_avatars` | 宣言 `avatar.oneOf[0].presetId` |
| `avatar.oneOf[1]` 文1 | 作成済みアバターを選べる | `gwm1_avatars` | 宣言 `avatar.oneOf[1]` |
| `avatar.oneOf[1].avatarId` 文1 | 作成済みアバターの ID を指定する | `gwm1_avatars` | 宣言 `avatar.oneOf[1].avatarId` |
| `speech` 文1 | 発話の入力を指定する | `gwm1_avatars` | 宣言 `speech` |
| `speech` 文2 | 音声か台本の一方を指定する | `gwm1_avatars` | 宣言 `speech` |
| `speech.oneOf[0]` 文1 | 発話用の音声ファイルを渡す | `gwm1_avatars` | 宣言 `speech.oneOf[0]` |
| `speech.oneOf[1]` 文1 | 読み上げ用の台本を指定する | `gwm1_avatars` | 宣言 `speech.oneOf[1]` |
| `speech.oneOf[1].text` 文1 | 発話の台本は文字列で指定する | `gwm1_avatars` | 宣言 `speech.oneOf[1].text` |
| `speech.oneOf[1].voice` 文1 | 台本用の声の上書きは任意 | `gwm1_avatars` | 宣言 `speech.oneOf[1].voice` |
| `speech.oneOf[1].voice` 文2 | 省略時はアバターの設定された声を使う | `gwm1_avatars` | 送信前は判定外（省略した値を Runway が決める） |
| `speech.oneOf[1].voice.oneOf[0]` 文1 | プリセットの声を選べる | `gwm1_avatars` | 宣言 `speech.oneOf[1].voice.oneOf[0]` |
| `speech.oneOf[1].voice.oneOf[1]` 文1 | 作成した声を選べる | `gwm1_avatars` | 宣言 `speech.oneOf[1].voice.oneOf[1]` |

## モデル別の照合結果

### `/v1/image_to_video`

| モデル ID | schema の照合 | 宣言に加えて検証する条件 |
| --- | --- | --- |
| `image_to_video/gemini_omni_flash` | 一致 | 公開 schema の宣言で検証 |
| `image_to_video/gemini_omni_flash_1.1` | 一致 | 先頭・末尾フレーム |
| `image_to_video/gemini_omni_flash_1.2` | 一致 | 先頭・末尾フレーム |
| `image_to_video/gen4.5` | 一致 | ProRes の出力形式とプロファイル、UTF-16 の prompt 上限 |
| `image_to_video/gen4_turbo` | 一致 | 公開 schema の宣言で検証 |
| `image_to_video/grok_imagine_1_5` | 一致 | 公開 schema の宣言で検証 |
| `image_to_video/grok_imagine_1_5_lite` | 一致 | 公開 schema の宣言で検証 |
| `image_to_video/h3_max` | 一致 | 先頭・末尾フレームと位置の重複 |
| `image_to_video/hailuo3` | 一致 | 参照音声には位置なしの参照画像が必要 |
| `image_to_video/hailuo3_highspeed` | 一致 | 位置を指定したフレームと参照画像、参照動画の MIME |
| `image_to_video/hailuo3_lite` | 一致 | 位置を指定したフレームと参照画像、参照動画の MIME |
| `image_to_video/happyhorse_1_0` | 一致 | UTF-16 の prompt 上限 |
| `image_to_video/happywan` | 一致 | キーフレームと参照媒体 |
| `image_to_video/happywan_prime` | 一致 | キーフレームと参照媒体、HDR の 4K 比率、キーフレームで使える 4K 比率 |
| `image_to_video/kling2.5_turbo_pro` | 一致 | 先頭・末尾フレーム |
| `image_to_video/kling3.0_4k` | 一致 | 先頭・末尾フレーム、マルチショットの条件 |
| `image_to_video/kling3.0_pro` | 一致 | 先頭・末尾フレーム、マルチショットの条件 |
| `image_to_video/kling3.0_standard` | 一致 | 先頭・末尾フレーム、マルチショットの条件 |
| `image_to_video/klingO3_4k` | 一致 | 先頭・末尾フレーム、マルチショットの条件、キーフレームと参照画像は合計最大 7 枚、参照画像の位置、末尾フレームとマルチショット |
| `image_to_video/klingO3_pro` | 一致 | 先頭・末尾フレーム、マルチショットの条件、キーフレームと参照画像は合計最大 7 枚、参照画像の位置、末尾フレームとマルチショット |
| `image_to_video/klingO3_standard` | 一致 | 先頭・末尾フレーム、マルチショットの条件、キーフレームと参照画像は合計最大 7 枚、参照画像の位置、末尾フレームとマルチショット |
| `image_to_video/kling_4` | 一致 | フレームの位置別と参照を含む上限、参照を使う時の prompt、非英語の文字数、HDR の解像度 |
| `image_to_video/kling_4_5` | 一致 | 実 API で確認した末尾フレームの prompt 必須、非英語の文字数、フレームの MIME |
| `image_to_video/kling_4_flash` | 一致 | 先頭と参照画像は合計 10 枚まで、参照を使う時の prompt、非英語の文字数 |
| `image_to_video/pixverse_v7` | 一致 | UTF-8 の prompt 上限 |
| `image_to_video/seedance2` | 一致 | 位置を指定したフレームと参照画像 |
| `image_to_video/seedance2_5` | 一致 | 位置を指定したフレームと参照画像、プレビューの出力形式 |
| `image_to_video/seedance2_5_flash` | 一致 | フレームと参照画像の混在を拒否、参照画像は 10 枚まで |
| `image_to_video/seedance2_6` | 一致 | フレームと参照画像の混在を拒否、参照画像は 30 枚まで |
| `image_to_video/seedance2_fast` | 一致 | 位置を指定したフレームと参照画像 |
| `image_to_video/seedance2_mini` | 一致 | 位置を指定したフレームと参照画像 |
| `image_to_video/veo3.1` | 一致 | 先頭・末尾フレーム、UTF-16 の prompt 上限 |
| `image_to_video/veo3.1_fast` | 一致 | 先頭・末尾フレーム、UTF-16 の prompt 上限 |
| `image_to_video/wan3` | 一致 | キーフレームと参照媒体、キーフレームの自動画角 |
| `image_to_video/wan3_prime` | 一致 | キーフレームと参照媒体、キーフレームの自動画角 |

### `/v1/text_to_video`

| モデル ID | schema の照合 | 宣言に加えて検証する条件 |
| --- | --- | --- |
| `text_to_video/gemini_omni_flash` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/gemini_omni_flash_1.1` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/gemini_omni_flash_1.2` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/gen4.5` | 一致 | ProRes の出力形式とプロファイル、UTF-16 の prompt 上限 |
| `text_to_video/grok_imagine_1_5` | 一致 | 参照音声と画像、画像参照時の解像度 |
| `text_to_video/grok_imagine_1_5_lite` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/h3_max` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/hailuo3` | 一致 | テキスト単独では具体的な `ratio` が必須。画像か動画を参照する場合は `ratio` の省略と `adaptive` を許す。参照音声には参照画像が必要 |
| `text_to_video/hailuo3_highspeed` | 一致 | adaptive の参照媒体、参照動画の MIME |
| `text_to_video/hailuo3_lite` | 一致 | 参照動画の MIME |
| `text_to_video/happyhorse_1_0` | 一致 | UTF-16 の prompt 上限 |
| `text_to_video/happywan` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/happywan_prime` | 一致 | HDR の 4K 比率 |
| `text_to_video/kling2.5_turbo_pro` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/kling3.0_4k` | 一致 | マルチショットの条件 |
| `text_to_video/kling3.0_pro` | 一致 | マルチショットの条件 |
| `text_to_video/kling3.0_standard` | 一致 | マルチショットの条件 |
| `text_to_video/klingO3_4k` | 一致 | マルチショットの条件 |
| `text_to_video/klingO3_pro` | 一致 | マルチショットの条件 |
| `text_to_video/klingO3_standard` | 一致 | マルチショットの条件 |
| `text_to_video/kling_4` | 一致 | 非英語の文字数、HDR の解像度と実 API で確認した 4K HDR の受理 |
| `text_to_video/kling_4_5` | 一致 | 非英語の文字数、ドラフト再生成の入力 |
| `text_to_video/kling_4_flash` | 一致 | 非英語の文字数 |
| `text_to_video/muse_video_2` | 一致 | 参照音声の MIME |
| `text_to_video/pixverse_v7` | 一致 | 参照画像タグの一意性、自動画角と参照音声の視覚入力、UTF-8 の prompt 上限、参照動画・音声の MIME |
| `text_to_video/seedance2` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/seedance2_5` | 一致 | ドラフト再生成の入力とプレビューの出力形式。通常生成の `4398:1886` とドラフトの 4K MOV 再生成を実 API で確認 |
| `text_to_video/seedance2_5_flash` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/seedance2_6` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/seedance2_fast` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/seedance2_mini` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/veo3.1` | 一致 | UTF-16 の prompt 上限 |
| `text_to_video/veo3.1_fast` | 一致 | UTF-16 の prompt 上限 |
| `text_to_video/wan3` | 一致 | 公開 schema の宣言で検証 |
| `text_to_video/wan3_prime` | 一致 | 公開 schema の宣言で検証 |

### `/v1/video_to_video`

| モデル ID | schema の照合 | 宣言に加えて検証する条件 |
| --- | --- | --- |
| `video_to_video/aleph2` | 一致 | 編集区間と絶対・相対時刻の整合性、ProRes の出力形式 |
| `video_to_video/gemini_omni_flash` | 一致 | 公開 schema の宣言で検証 |
| `video_to_video/gemini_omni_flash_1.1` | 一致 | 公開 schema の宣言で検証 |
| `video_to_video/gemini_omni_flash_1.2` | 一致 | mode ごとの出力欄と参照画像 |
| `video_to_video/hailuo3` | 一致 | 参照音声には参照画像が必要 |
| `video_to_video/hailuo3_highspeed` | 一致 | 元映像と参照動画の MIME |
| `video_to_video/hailuo3_lite` | 一致 | 元映像と参照動画の MIME |
| `video_to_video/happywan` | 一致 | 編集・延長の長さ、比率、参照媒体 |
| `video_to_video/happywan_prime` | 一致 | 編集・延長の長さ、比率、参照媒体、HDR の 4K 比率 |
| `video_to_video/klingO3_4k` | 一致 | 動画編集でのマルチショットの拒否、マルチショットの条件、参照画像の位置と上限 4 枚 |
| `video_to_video/klingO3_pro` | 一致 | 動画編集でのマルチショットの拒否、マルチショットの条件、参照画像の位置と上限 4 枚 |
| `video_to_video/klingO3_standard` | 一致 | 動画編集でのマルチショットの拒否、マルチショットの条件、参照画像の位置と上限 4 枚 |
| `video_to_video/kling_4` | 一致 | フレームの位置別と参照を含む上限、非英語の文字数、HDR の解像度、実 API で duration を確認 |
| `video_to_video/kling_4_flash` | 一致 | 元映像を含む動画の上限、非英語の文字数 |
| `video_to_video/pixverse_v7` | 一致 | 参照画像タグの一意性、自動画角と参照音声の視覚入力、UTF-8 の prompt 上限、元映像と参照動画・音声の MIME |
| `video_to_video/seedance2` | 一致 | 公開 schema の宣言で検証 |
| `video_to_video/seedance2_5` | 一致 | 編集・延長 mode の条件、プレビューの出力形式 |
| `video_to_video/seedance2_5_flash` | 一致 | 編集・延長 mode の条件 |
| `video_to_video/seedance2_6` | 一致 | 編集・延長 mode の条件 |
| `video_to_video/seedance2_fast` | 一致 | 公開 schema の宣言で検証 |
| `video_to_video/seedance2_mini` | 一致 | 公開 schema の宣言で検証 |

### `/v1/video_upscale`

| モデル ID | schema の照合 | 宣言に加えて検証する条件 |
| --- | --- | --- |
| `video_upscale/enhance_frame_rate` | 一致 | 公開 schema の宣言で検証 |
| `video_upscale/magnific_video_upscaler_creative` | 一致 | 公開 schema の宣言で検証 |

### `/v1/video_to_hdr`

| モデル ID | schema の照合 | 宣言に加えて検証する条件 |
| --- | --- | --- |
| `video_to_hdr/ruby` | 一致 | HDR ProRes の出力形式 |

### `/v1/character_performance`

| モデル ID | schema の照合 | 宣言に加えて検証する条件 |
| --- | --- | --- |
| `character_performance/act_two` | 一致 | 公開 schema の宣言で検証 |

### `/v1/avatar_videos`

| モデル ID | schema の照合 | 宣言に加えて検証する条件 |
| --- | --- | --- |
| `avatar_videos/gwm1_avatars` | 一致 | 公開 schema の宣言で検証 |


## 資料間の差

固定版の schema と現在の公開 OpenAPI をプログラムで比較した。公開 OpenAPI の現在の値を採用し、版の違いだけを調べる POST は発行していない。
[KB の固定版](https://raw.githubusercontent.com/runwayml/openapi/0e1a8daa5e22c1b921ac061cc393ad8605e3332c/openapi.json) · [公開 OpenAPI](https://docs.dev.runwayml.com/openapi.json)

| 対象 | 照合結果 |
| --- | --- |
| image-to-video | `kling_4_5`、`pixverse_v7`、`seedance2_6` を追加。削除は 0 件。 |
| text-to-video | `kling_4_5`、`muse_video_2`、`pixverse_v7`、`seedance2_6` を追加。削除は 0 件。 |
| video-to-video | `pixverse_v7`、`seedance2_6` を追加。削除は 0 件。 |
| ほかの 4 endpoint | モデルの追加と削除は 0 件。 |
| `image_to_video/gen4_turbo` | 公開版の `additionalProperties: false` を維持。 |
| 3 endpoint の `happywan_prime` | 公開版の 4K 比率と `dynamicRange` を採用し、HDR に 4K 比率を要求。 |
| 3 endpoint の `seedance2_5` | 固定版と入力ガイドの 24 比率に対し、公開版は 28 比率を列挙。追加された値は `4398:1886`、`3326:2494`、`2880:2880`、`2494:3326`。通常の text-to-video の実 API は `4398:1886` を受理した。残り 3 種は同じ公開 OpenAPI の列挙に従う。 |
| `text_to_video/seedance2_5` | 公開版は `enhanceResolution` を追加し、4K と MOV への再生成を記載。入力ガイドの 1080p・MP4 と食い違うため、下記の実応答に従う。 |
| `text_to_video/seedance2_5` のドラフト有効期間 | 入力ガイドは 7 日、公開 OpenAPI の説明は 14 日。job の欄からドラフトの作成時刻を取得できないため、送信前の検証対象外。 |
| `image_to_video/kling_4_5` の末尾フレーム | 公開 OpenAPI の配列の説明は `promptText` を必須とし、モデルガイドは任意とする。実 API は prompt の追加を求めて HTTP 400 を返したため、末尾を指定する時は prompt を要求する。 |
| Kling 4.0 の 4K と HDR | 入力ガイドは 720p と 1080p を記載し、公開 OpenAPI は 4K 比率と HDR も宣言する。実 API は text-to-video の `ratio: "3840:2160"` と `hdr: true` を一緒に受理した。 |
| `video_to_video/kling_4` の `duration` | 入力ガイドは元動画の長さを引き継ぐと記載。公開版は 3〜30 秒の欄を宣言。実測では `duration: 3` を受理して約 3 秒を出力したため、公開版の欄を受け付ける。 |
| `video_to_video/klingO3_*` の `providerSettings.multiPrompt` | 公開版は宣言する一方、入力ガイドはマルチショットの適用先を text-to-video と image-to-video とする。実応答が `multiPrompt` を名指しで拒否したため、3 モデルの送信前にこの欄を拒む。 |
| 媒体ファイルの制約 | bytes、画素数、長さ、FPS、codec、媒体に基づく合計時間や比率は SP-GEVANNI-165 に従い送信前の検証対象外。 |

## 実 API の応答

取得日は 2026-12-21 JST。Runway の開発用 project で合成素材だけを使用した。見積もりの累積は 648 credits、task が返した最終の `cost` の合計は 586 credits。Runway が task を発行しなかった試行は最終の `cost` を返さなかった。
[Runway 入力ガイド](https://docs.dev.runwayml.com/assets/inputs/#video-inputs) · [Runway API 料金](https://docs.dev.runwayml.com/guides/pricing/)

| Job | 応答と観測結果 | task ID | 送信前見積もり | `estimatedCost.credits` | `cost.credits` |
| --- | --- | --- | ---: | ---: | ---: |
| Seedance 2.5 の 4 秒ドラフト | HTTP 200、`SUCCEEDED`、854×480 の MP4。 | `39092818-5aeb-44d1-bee3-dceda2dd265b` | 80 | 80 | 80 |
| Seedance 2.5 の 4K MOV への再生成 | HTTP 200、`SUCCEEDED`、3840×2160 の MOV。 | `d1260a12-fe83-4a2c-876d-46b2d04e0374` | 440 | 440 | 440 |
| Kling 4.0 の 3 秒の動画編集 | HTTP 200、`SUCCEEDED`。4.000 秒の入力から 3.041995 秒の動画を出力。 | `efa09b18-8dfc-4744-ba57-05c9b0d2bbbd` | 76 | 66 | 66 |
| Kling O3 Standard のマルチショット動画編集 | HTTP 400、`multiPrompt is not supported for video-to-video.` | 発行なし | 52 | 応答なし | 応答なし |

## 資料間の差に対する追加の実 API 試験

2026-12-21 JST に生成要求を 3 件送信し、受理された 2 件には直ちに DELETE を一度送った。次の GET は 2 件とも HTTP 404 を返したため、最終状態と `cost` は取得できなかった。試験前の既知の `cost` 586 credits と今回の全額負担を見込んだ 703 credits を合わせた積算は 1,289 credits だった。
[Runway モデルガイド](https://docs.dev.runwayml.com/guides/models/) · [Runway 入力ガイド](https://docs.dev.runwayml.com/assets/inputs/#video-inputs) · [Kling 4.0 の Runway 公式料金](https://dev.runway.com/learn/kling-4-0-api)

| Job | POST の応答 | task ID | 全額負担の見積もり | `estimatedCost.credits` | DELETE と GET |
| --- | --- | --- | ---: | ---: | --- |
| Kling 4.5 の 3 秒ドラフト。末尾フレームを指定し `promptText` を省略 | HTTP 400、`Add a prompt to use a last frame.` | 発行なし | 74 | 応答なし | 対象 task なし |
| Kling 4.0 の 3 秒生成、`ratio: "3840:2160"`、`hdr: true` | HTTP 200 | `201d1b97-deb9-45e1-8bbe-ee59d8600ba0` | 189 | 189 | HTTP 204、HTTP 404 |
| Seedance 2.5 の通常生成 4 秒、`ratio: "4398:1886"` | HTTP 200 | `a0d0ecf8-e660-402a-97af-95145172bc57` | 440 | 440 | HTTP 204、HTTP 404 |
