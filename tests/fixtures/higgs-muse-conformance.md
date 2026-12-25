# Higgsfield の Muse Image 2.0 と Muse Video 2.0 の公開仕様との照合

SP-GEVANNI-207 と SP-GEVANNI-165 の確認を、2026-12-25 JST に取得した文書で行った。
各モデルの API 文書の URL、SHA-256、入力の JSON Schema は [fixture](higgs-muse-models.json) に置く。

- 欄、型、既定値、列挙値、範囲、必須の欄は、[schema の比較](../test_higgsfield_muse.py) が fixture と登録後の schema を照合する。
- 同じ endpoint について Console が公開する文書 (`https://dash.higgsfield.ai/models/<model の ID>/llms.txt`) の入力の JSON Schema は、6 件とも API 文書と一致した。Usage notes の条件にも違いは無い。
- 同じ日の Model API Reference の全 family のページが載せる生成の endpoint は 102 件で、`gev higgs` の model の ID の集合と一致した。人物参照の学習 (`POST /v1/custom-references`) は数えない。

## 説明文と Usage notes の条件

「宣言」は欄の JSON Schema の制約を指す。

| model | 条件 | 確認 |
| --- | --- | --- |
| `meta/muse-image-2.0/edit` | `image_urls` は 1〜10 件 | 宣言 |
| `meta/muse-video-2.0/reference-to-video` | 画像、動画、音声のどれか一つ以上が必要。schema の `not` も同じ条件を示す | 規則。三つの欄の位置を返す |
| `meta/muse-video-2.0/reference-to-video` | 画像 20 件、動画 5 件、音声 5 件まで。混ぜてよい | 宣言 |
| `meta/muse-video-2.0/reference-to-video` | `@Image1`、`@Video1`、`@Audio1` は各種類の最初の file を指す | 欄の説明に記載。範囲外の番号を拒む条件は文書に無い |
| `meta/muse-video-2.0/edit` | 編集元は `video_url`。参照画像は 20 件まで | 宣言 |
| `meta/muse-video-2.0/extend` | 続きを作る動画は `video_url` | 宣言 |
| `meta/muse-video-2.0/extend` | 出力の縦横比は元の動画が決める。`aspect_ratio` も受け付ける | 欄の説明に記載 |
| 動画を入力する 3 件 | 入力の動画は各 4 秒以上、合計 30 秒以内 | file の中身の制約なので、送信前の検証の対象外。欄の説明に記載 |
