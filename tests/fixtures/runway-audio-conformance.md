# Runway 音声モデルの入力条件の突合

SP-GEVANNI-165 と SP-GEVANNI-215 の対象は、Runway の音声系 8 エンドポイントの 23 組。2026-12-25 JST に取得した公開 OpenAPI の SHA-256 は `b41b01829f87dee5b13e321728f40a9fcc4b39558779ec28409a409bf6cfd2d8`。登録した ID、欄、型、列挙値、範囲、既定値、必須の欄は [fixture](runway-openapi-models.json) と [schema の比較テスト](../test_runway.py) で照合する。[公開 OpenAPI](https://docs.dev.runwayml.com/openapi.json)

| model ID | 説明文と入力ガイドにある入力条件 | 宣言、規則、検証 |
| --- | --- | --- |
| `sound_effect/seed_audio` | 参照音声を渡す時、prompt で 1 から順に `@Audio` 番号を参照する。 | `referenceAudios` は最大 3 件で音声 URI の宣言。参照タグの欠落、順序、存在しない参照を `test_runway_seed_sound_prompt_names_its_ordered_reference_audio` で検証。 |
| `sound_effect/mirelo_sfx_2_0` | 音声の長さは 0.1〜600 秒。 | `duration`、`numVariants`、`format`、`seed` を schema で照合。旧版の列挙値との差は下表。 |
| `sound_effect/eleven_text_to_sound_v2` | `duration` は 0.5〜30 秒。省略時は Runway が長さを決める。 | `duration` の範囲と既定値の省略、`loop` の既定値を schema で照合。 |
| `sound_effect/mirelo_sfx_2_1` | 音声の長さは 0.1〜600 秒。 | `duration`、`numVariants`、`format`、`seed` を schema で照合。 |
| `video_to_audio/mirelo_sfx_2_0` | 動画 URI 1 件と 1〜600 秒の `duration` が必要。入力動画は最長 600 秒で、指定した長さ以上。 | 動画 URI の必須と `duration` の範囲を schema で照合。入力動画自体の長さは SP-GEVANNI-165 の検証対象外。旧版の列挙値との差は下表。 |
| `video_to_audio/seed_audio_1_5` | 動画 URI と対象の言語が必要。用語集の各組に原語と訳語を指定する。 | 必須の動画 URI と言語、`glossaries` の既定値と要素を schema で照合。 |
| `video_to_audio/mirelo_sfx_2_1` | 動画 URI 1 件と 1〜600 秒の `duration` が必要。入力動画は最長 600 秒で、指定した長さ以上。 | 動画 URI の必須と `duration` の範囲を schema で照合。入力動画自体の長さは SP-GEVANNI-165 の検証対象外。 |
| `speech_to_speech/eleven_multilingual_sts_v2` | `media.type` が選ぶ音声または動画 URI と、Runway のプリセット音声を指定する。 | `media.type` で URI の型を切り替え、`voice.type` でプリセットを指定する。schema と `test_runway_speech_conversion_checks_the_file_against_its_declared_media_type` で照合。 |
| `text_to_speech/seed_audio` | 任意の `voice` は参照音声。省略時は Runway が声を選ぶ。 | 参照音声の URI と `voice.type` の値を schema で照合。 |
| `text_to_speech/eleven_v4` | Runway のプリセットかカスタム音声を指定する。 | プリセット ID またはカスタム音声の UUID を `voice.type` で切り替える宣言を schema で照合。 |
| `text_to_speech/gemini_3.8_flash_tts` | `turns[].speaker` は `voiceIds` の位置。既定の参照位置は 0。1 人なら 1 turn を使い、対話では話者を交互にする。 | 欄の長さと値は schema で照合。位置と会話の規則は `test_runway_gemini_speech_uses_configured_voices_and_alternates_dialogue` で検証。 |
| `text_to_speech/gemini_3.8_flash_lite_tts` | `turns[].speaker` は `voiceIds` の位置。既定の参照位置は 0。1 人なら 1 turn を使い、対話では話者を交互にする。 | 欄の長さと値は schema で照合。位置と会話の規則は `test_runway_gemini_speech_uses_configured_voices_and_alternates_dialogue` で検証。 |
| `text_to_speech/eleven_multilingual_v2` | `promptText` は UTF-16 コード単位で最大 1,000。 | schema の長さに加えて、境界を `test_runway_eleven_multilingual_speech_caps_the_prompt_in_utf16_units` で検証。 |
| `text_to_speech/eleven_v3` | Runway のプリセットかカスタム音声を指定する。 | 代表モデルの既存の schema を照合。入力の UI metadata を REST で検証。 |
| `text_to_speech/eleven_v4_turbo` | Runway のプリセットかカスタム音声を指定する。 | プリセット ID またはカスタム音声の UUID を `voice.type` で切り替える宣言を schema で照合。 |
| `text_to_speech/seed_audio_1_5` | 参照音声は最大 6 件、参照画像は最大 1 件。動画 URI と参照音声を指定する `voice` は任意。 | URI の媒体別の型、要素数、`voice.type`、速度・音量・音程の既定値を schema で照合。 |
| `text_to_speech/fish_drama_3` | `voice` の形式は `preset`。省略時 Runway が sarah を選ぶ。出力欄の名前は `outputFormat`。 | 音声と出力の形、列挙値、既定値を schema で照合。 |
| `text_to_speech/fish_s2_1_pro` | `voice` の形式は `fish-preset`。省略時 Runway が sarah を選ぶ。出力欄の名前は `format`。 | 音声と出力の形、列挙値、既定値を schema で照合。代替 provider の要求とダウンロードを `test_runway_audio_generation_routes_and_downloads_the_ordered_audio` で検証。 |
| `text_to_music/eleven_music_v2_5` | prompt と計画のどちらか一方が必要。計画に `duration`、`instrumental` は併用不可。全区間は計 3,000〜600,000 ms。歌詞は区間ごとに最大 30 行、1 行最大 200 文字。 | 入力方式の必須を `test_runway_music_requires_one_input_mode` で検証。衝突する全欄と、計画または prompt を使う二通りの直し方を `test_runway_music_identifies_all_plan_conflicts_and_two_valid_repairs` で検証。全区間の長さと歌詞の行制約を `test_runway_music_validates_composition_duration_and_lyric_lines` で検証。prompt の時に長さを省略すると Runway が 30 秒を選ぶ。gevanni の schema は既定値を宣言せず、値を補わない。 |
| `text_to_music/ace_music_v1` | `instrumental` が true の時は `lyrics` を使えない。 | `test_runway_ace_music_accepts_lyrics_only_when_the_track_can_have_vocals` で該当する欄と修正方法を検証。 |
| `voice_dubbing/eleven_voice_dubbing` | 音声 URI と対象の言語が必要。任意の `numSpeakers` は正の整数。 | 必須の audio URI、言語、`numSpeakers` の下限を schema で照合。 |
| `voice_isolation/eleven_voice_isolation` | 音声 URI が必要。Runway は入力音声自体の長さを 4.6 秒より長く 3,600 秒より短いものに限る。 | URI の必須と型を schema で照合。入力音声自体の長さは SP-GEVANNI-165 の検証対象外。 |
| `audio_to_audio/seed_audio_1_5` | 音声 URI と抽出する音を指定する prompt が必要。 | URI の媒体、`promptText` の必須と長さを schema で照合。 |

[Runway API Reference](https://docs.dev.runwayml.com/api/) · [Runway 入力ガイド](https://docs.dev.runwayml.com/assets/inputs/)

[REST のテスト](../test_server_runway.py) は `/api/providers/runway/models` の音声モデル集合と `/api/providers/runway/schema` の `ui.important`、`ui.field`、`ui.seed` を照合する。

## 公開版と固定版の差

| 対象 | 固定版と公開版の差 | 採用した契約と検証 |
| --- | --- | --- |
| `sound_effect/mirelo_sfx_2_0`、`video_to_audio/mirelo_sfx_2_0` | 固定版の `format` に `flac` がある。公開版は `mp3`、`wav` の 2 値。 | 公開版の 2 値を宣言し、fixture で照合する。 |
| `text_to_music/eleven_music_v2_5` | 固定版は `promptText` が必須で、`duration` の既定値が 30 秒。公開版は `compositionPlan` を持ち、`promptText` が条件付きで、`duration` の既定値を schema に持たない。 | 公開版の宣言を fixture で照合し、公開資料の説明に従う入力の組み合わせを規則のテストで検証する。 |
| `sound_effect/mirelo_sfx_2_1`、`video_to_audio/mirelo_sfx_2_1`、`video_to_audio/seed_audio_1_5`、`text_to_speech/fish_drama_3`、`text_to_speech/fish_s2_1_pro`、`text_to_speech/seed_audio_1_5`、`text_to_music/ace_music_v1` | 公開版に 7 組が加わった。音声の 8 path に削除された組はない。 | 公開版の 7 組をモデル ID と schema のテストで照合する。 |

固定版と公開版の差は両方の OpenAPI の model 分岐を比較した。実 API での試行は行っていない。[固定版 OpenAPI](https://github.com/runwayml/openapi/blob/0e1a8daa5e22c1b921ac061cc393ad8605e3332c/openapi.json) · [公開 OpenAPI](https://docs.dev.runwayml.com/openapi.json)
