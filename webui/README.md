# gevanni Playground

Playground は gevanni の REST の API を同じ origin の `/api/` から呼ぶ React の画面です。provider と model の選択、parameter の入力、入力ファイルの upload、生成、試行の履歴、生成物の表示と download、job の JSON の書き出しを扱います。

## 開発

repository の root で `gev serve --root <作業 directory>` を起動し、次の command を `webui/` で実行します。Vite は `/api` を `http://127.0.0.1:8000` に proxy し、ほかの path (`/models`、`/settings`、`/models/...`、`/jobs/...`) には `index.html` を返します。秘密値が必要な server の起動は repository の development に従います。

```sh
npm ci
npm run dev
```

```sh
npm test
npm run build
```

`build` は TypeScript の型検査と Vite の build を行い、`../src/gevanni/server/webui/` の内容を置き換えます。この build 済みの file を source の変更とともに commit します。`node_modules/` は追跡しません。`gev serve` は package 内の WebUI を配信し、利用時には Node.js を使いません。

公開前は repository の root で `python scripts/check_webui.py` を実行します。一時 directory に build し直し、package 内の WebUI と file 名、bytes が一致することを検査します。不一致なら終了 code 1 を返し、package 内の file は変更しません。

## 画面の構成

Playground は五つの画面を URL で開きます (spec の SP-GEVANNI-128、135)。画面の切り替えには filmstrip と同じ `react-router` を使い、route の定義は `routes.ts` にあります。URL を直接開いた時と読み込み直した時も同じ画面を開き、browser の戻ると進むで前の画面に戻ります。

| URL | 画面 |
|---|---|
| `/` | top page。左に全ての provider と model を横断した job の履歴をサムネイルで並べ、右に Models の画面へ移る検索の欄と、最近使った model を置きます |
| `/models` | Models の画面。全ての provider の model を、検索の欄、provider で絞り込む chip、provider ごとのまとまりで示します (SP-GEVANNI-135) |
| `/settings` | Settings の画面。表示の言語と、service が使う保管庫の場所を示して変えさせます (SP-GEVANNI-140) |
| `/models/<provider>/<model>` | model の画面。左にその provider と model の試行の履歴、右にその model の job を作る編集欄を置きます |
| `/jobs/<job の ID>` | 生成結果のページ。左にその job の送った設定、task ごとの状態と生成物、job への操作、右にその job で送った設定が入った編集欄を置きます |

model の ID は書き換えずに path に置き、ID の `/` もそのまま path に置きます (`/models/fal/kotoba-technologies/kotoba-stt/v1/speech-to-text`)。存在しない provider、model、job の URL と、どの画面でもない URL では、存在しないことと top page への link を示します。

全ての画面の左に、filmstrip の sidebar と同じ組み方の menu を置きます (SP-GEVANNI-135)。sidebar は logo (top page への link) と、Home (`/`)、Models (`/models`)、Settings (`/settings`) の項目を持ち、開いている画面の項目に filmstrip の選択の線を引きます。model の画面と生成結果のページは Models の下の画面として扱い、Models の項目に線を引きます。項目は `Menu.tsx` の `MENU_ITEMS` に並べます。幅が 700px 未満の時は、sidebar の代わりに上の bar に menu の button を置き、filmstrip の navigation drawer と同じく左から menu を開きます。項目を選ぶと、その画面へ移って menu を閉じます。

top page、model の画面、生成結果のページは filmstrip の asset の詳細画面と同じ組み方をとります。PC の幅では、結果を Stage の色の左の領域に、操作を Panel の色の右の inspector に置きます。inspector は画面の高さに固定し、編集欄では Generate を常に下端に表示します。上の bar には、provider / model / job の現在の場所を置きます。幅が 700px 未満の時は、上の bar に menu の button と logo を置き、bar の切り替えで左右の一方を表示します。Models の画面、Settings の画面、存在しない URL の画面は左右に分けず、幅が狭い時も画面の全体を表示します。

- top page の右には、入力した語で絞り込んだ Models の画面 (`/models?q=<語>`) へ移る検索の欄と、最近使った model を置きます。WebUI は top page が読んだ job の履歴から、model ごとに job の数と最後に使った日時 (service が job を受け付けた時刻) を数え、最後に使った日時の新しい順に最大 8 件の model を示します。各 model はその model の画面を開きます。provider ごとの model の索引は top page に置きません
- Models の画面は、REST の API の job の一覧 (`GET /api/jobs`) から model ごとに job の数と最後に使った日時を数え、各行に示します。provider のまとまりは、そのまとまりの model を最後に使った日時の新しい順に並べ、使ったことの無い provider をその後に REST の API の一覧の順で並べます。まとまりの中の行も、最後に使った日時の新しい順に並べ、使ったことの無い model をその後に REST の API の一覧の順で並べます。まとまりは閉じた状態で始まります。検索の語か provider の chip がある時は、一致する model を持つまとまりだけを開いて示します
- Models の画面の検索は、入力した語の全てを provider の名前か model の ID に含む model に絞り込みます (「fal edit」は fal の edit の model)。provider の chip は複数を選べ、選んだ provider の model に絞り込みます。WebUI は検索の語と選んだ chip を URL の `q` と `provider` に置くので、読み込み直した時と browser の戻るで同じ絞り込みを示します
- REST の API の provider の一覧が、ある provider の `credentials` を `configured: false` と返した時、WebUI はその provider の model の画面と生成結果のページの編集欄で Generate を止め、その provider の認証情報が service に設定されていないことを編集欄の下端に示します (SP-GEVANNI-138)。Export JSON は止めません。Models の画面の行とまとまり、top page の最近使った model にも、認証情報が無いことを示します。WebUI は、`credentials` を返さない service の provider と、`credentials` に載っていない provider を、認証情報が揃っている provider として扱い、今の振る舞いのまま job を送ります
- top page のサムネイルは、job の最初の画像の生成物について、REST の API が縮めた JPEG (`/api/jobs/<job の ID>/tasks/<task の番号>/artifacts/<順番>/thumbnail`) だけを読み込み、元の生成物の bytes を読み込みません (SP-GEVANNI-141)。縮めた画像が返らない時は、画像の生成物であることと job の状態を示します。動画、音声、JSON の生成物と、生成物の無い job でも、その種類と状態を示します。生成結果のページは元の画像を示します。各サムネイルはその job の生成結果のページを開きます
- model の画面の履歴は、REST の API の job の一覧を `provider` と `model` で絞り込んで読みます (SP-GEVANNI-130)。各試行の Open result は生成結果のページを、Reuse settings はその job の生成結果のページを開き、編集欄にその設定を入れます
- 生成結果のページの編集欄は、開いた時にその job で送った model、parameter、入力の記述、生成の回数、並列数、matrix を入れて示します。そのまま、または値を変えて Generate を押すと新しい job になり、その job の生成結果のページを開きます。元の job は変わりません。編集欄は schema の既定値を欄に示すので、元の job が省いた parameter は既定値を明示して送ります
- 幅が狭い時、model の画面は編集欄を、生成結果のページは結果を先に示します。Reuse settings は編集欄を、生成の受理は結果を表示します
- Settings の画面は、filmstrip の account の設定の画面と同じく、Panel の色の枠に設定を一つずつ置きます。WebUI は REST の API の `GET /api/settings` を、WebUI を開いた時と Settings の画面を開くたびに読み、`PUT /api/settings` で変えた設定だけを送ります (SP-GEVANNI-139)。Settings の画面を開くたびに読むので、service を起動し直した後に開くと、新しく使い始めた保管庫を示します。service が設定を返さない時 (`/api/settings` を持たない service を含む)、Settings の画面は設定を読めないことと理由を示し、ほかの画面は英語のまま使えます
- 表示の言語は、WebUI が辞書を持つ言語と「未設定」から選び、選んだ時に保存します。各言語は、その言語での名前 (`Intl.DisplayNames`) で、`lang` 属性を付けて示します。辞書の無い言語が保存されている時も、選んだ状態として示します
- 保管庫の場所は、service が今使っている場所、その選ばれ方 (`gev serve` の `--store-dir`、Settings で保存した場所、既定の場所)、保存した場所を並べて示します。保存した場所は service を次に起動した時に効くこと、前の保管庫にしか無い生成物と入力は新しい保管庫へ写すまで表示できないことを常に示します。保存した場所と今の場所が違い、次の起動で場所が変わる時は、その旨を示します。`--store-dir` で場所が決まっている時は、保存した場所が効かないことを示します。WebUI は path の形を自分で検査せず、service が HTTP 422 で拒んだ時はその理由を入力の欄の下に示します

試行は一件ごとに、左の列に状態、受け付けた時刻、model、送った設定、操作を置き、右の列に task ごとの生成物を並べます。送った設定では、同じ provider と model の一つ前の試行と値が違う parameter に filmstrip の選択の線を引き、変えた件数を示します。

## 部品と data

- `App.tsx`: router と五つの画面の route。`routes.ts` は path の定義と、Models の画面の絞り込みと URL の対応、model と job の URL の組み立て。
- `Screen.tsx`: 全ての画面に共通の sidebar、bar、現在の場所、幅が狭い時の表示の切り替え。`Menu.tsx` は logo、menu の項目、PC の幅の sidebar、幅が狭い時の drawer。
- `catalog.tsx`: REST の API の provider と model の一覧と、provider ごとの認証情報の有無を App の中で一度だけ読み、画面の間で共有します。`Credentials.tsx` は認証情報の無い provider の印。
- `usage.ts`: job の一覧から model ごとの job の数と最後に使った日時を数える関数と、Models の画面が job の一覧を読む hook。
- `HomePage.tsx`、`JobTiles.tsx`、`RecentModels.tsx`: top page、job のサムネイルの格子、top page の右の検索の欄と最近使った model。
- `ModelsPage.tsx`: Models の画面。
- `settings.tsx`: service の設定を App の中で読み、画面の間で共有し、保存します。読んだ時と表示の言語を保存した時に、`setDisplayLanguage` で画面の言語を保存した言語に合わせます。後から始めた読み込みか保存の応答だけを使い、古い応答で新しい値を戻しません。`SettingsPage.tsx` は Settings の画面。
- `ModelPage.tsx`: model の画面。provider と model が一覧にあることを確かめてから開きます。
- `JobPage.tsx`: 生成結果のページ。
- `NotFound.tsx`: 存在しない URL の表示。`ModelName.tsx` は model の ID の先頭の所有者 (`kotoba-technologies/`) を控えめに示します。
- `useJobDraft.ts`: 一つの provider と model の job の form の状態と、送信前の REST の検証と送信。browser に独自の job の検証規則は置きません。認証情報の無い provider の job は送りません。
- `JobEditor.tsx`: 編集欄。`SchemaForm.tsx` は rjsf に JSON Schema の解釈を任せ、Base UI の widget と template を渡します。
- `useTrials.ts`: 全ての job、一つの provider と model の job、一つの job のいずれかを読みます。初回、手動の更新、送信の受理後、操作の完了後、polling の全てで、API の一覧と詳細から履歴を読み直します。新しい読み込みは古い読み込みを止めます。最新の表示に `running` がある時は、読み込みの完了から 1.5 秒後に同じ読み込みを行います。`interrupted` の試行は利用者の取得と取消を待ちます。
- `types.ts`: form の job、試行、生成ごとの結果と生成物、service の設定の型。
- `TrialHistory.tsx`: 試行を新しい順に縦に表示する部品と、一つの試行の部品 (`TrialEntry`)。別の見せ方を足す時は、`useTrials` が返す同じ data を新しい部品へ渡せます。
- `TrialSettings.tsx`: 試行の送った設定の一覧と、同じ model の一つ前の試行との差。
- `status.ts`: job と task の状態から、辞書の状態の名前の key と、filmstrip の状態の色の役割への対応。service が返す状態のうち表に無いものは、その状態の語のまま示します。
- `ArtifactView.tsx`: 画像、動画、音声、JSON と download。download には file の応答の Blob をそのまま使います。
- `download.ts`: REST に送る job の mapping を JSON にして書き出します。form も履歴も同じ関数を使います。
- `src/ui/`: Base UI の共通部品 (`Button` と `IconButton`、`Controls`、`Display`、`Icon`)、幅の判定 (`mobile.ts` の `isMobile` と、filmstrip と同じ `useMobile`)、gevanni の logo の mark (`BrandMark`) と CSS。`Button` は filmstrip と同じく、`render` に React Router の `Link` を渡すと link として振る舞います。mark は、閉じきらない輪 (試行の繰り返し) を生成物の点が閉じる形で、G にも読める。filmstrip とは teal から橙への色と線の太さだけを共有し、filmstrip の傾いた四角い枠は使わない。`tokens.css` の前半は filmstrip の `frontend/src/shared/ui/tokens.css` と同じ値と命名で、後半に Playground だけの値を置きます。gevanni は IBM Plex Sans JP を同梱しないため、後半で `--font-ui` の fallback に Hiragino Sans を加え、Apple の端末で 500 と 600 の太さを出します。部品の形と色は filmstrip の `shared/ui/ui.css` に合わせています。

`SchemaForm.tsx` は、null と一つの型を組み合わせた `anyOf` を、form に渡す schema のコピーで `type: [型, "null"]` に変換します。rjsf の既定値の計算にも同じ schema を渡すため、欄の既定値と job の値が対応します。enum には null の選択肢 (英語の辞書では Not set) を加え、null と組み合わせた const もその値と null を選べる enum に変換します。数値や text の欄を空にすると null を返します。元の REST の API の schema と job の形式は保持し、複数の値の型を持つ `anyOf` と `oneOf`、null を伴わない const は rjsf の既存の描き方を使います。

null を許す配列では、rjsf が `minItems` に合わせて要素を自動追加する動作を抑えます。配列の最後の要素を削除すると null を返すため、`minItems: 1` の配列でも空の欄を未指定のまま扱えます。

## 文言と表示の言語

画面の文言は、filmstrip と同じ `i18next` と `react-i18next` で、言語ごとの辞書から示します (spec の SP-GEVANNI-131、132)。component は `useTranslation` の `t` で辞書の key を指し、文言を直接書きません。最初の辞書は英語だけです。

- 辞書は `src/i18n/locales/<言語>/<namespace>.json` に置きます。filmstrip の `src/shared/i18n/locales/` と同じく、file 名が namespace、directory が言語で、`src/i18n/index.ts` が全ての file をまとめて読み込みます。別の言語は、同じ file の組を新しい directory に置くと読み込まれます
- namespace は三つです。`ui` は `src/ui/` の共通部品の文言で、filmstrip の `ui` と同じ key (`actions.choose` など) を使います。`playground` は menu と画面の文言、`schemaForm` は schema から作る form の部品の文言です。`schemaForm` の `rjsf` には、rjsf が自分で出す文言 (union の選択肢の名前 "Option 1" など、`TranslatableString` の全て) を rjsf の名前のまま置き、`SchemaForm.tsx` が rjsf の `translateString` に渡します
- 表示の言語を変える関数は `src/i18n/index.ts` の `setDisplayLanguage` だけです。`settings.tsx` が、service に保存した言語、または未設定の時は null を渡して呼びます (SP-GEVANNI-140)。言語を選んでいない時、保存した言語の辞書が無い時、選んだ言語の辞書に key が無い時は英語で示します。WebUI を開いてから service の設定が届くまでは英語で示します
- 日付と時刻は `src/i18n/format.ts` が表示の言語で組みます。形は filmstrip の `formatDate`、`formatDateTime` に合わせ、試行の時刻は秒まで示します。`<html>` の `lang` も表示の言語に揃えます
- model の ID、provider の名前、schema から作る form の欄の名前と説明文、job の値、service が返す error の文は、翻訳せずにそのまま示します
- `src/i18n/i18next.d.ts` は英語の辞書から key の型を作り、辞書に無い key を `tsc` が拒みます。filmstrip は同じ宣言を `i18next-cli` で生成しますが、gevanni は辞書の JSON の型を直接使います。`src/i18n/typecheck.ts` は、辞書に無い key が型の検査で拒まれることを build のたびに確かめます

test は次を確かめます (`src/i18n/i18n.test.tsx`)。

- menu と五つの画面が英語の辞書の文言を示すこと
- 辞書に無い key を求めないこと。`src/testI18n.ts` が辞書に無い key を集め、`src/testSetup.ts` が全ての test の後に空であることを確かめます
- key の一部だけを持つ言語の辞書では、無い key を英語で示し、日付をその言語で組むこと
- 辞書の全ての文言を ⟦ ⟧ で囲んだ test 用の言語 (`en-XA`) で各画面と、認証情報の無い provider の表示と、Settings の画面の各状態を開き、⟦ ⟧ の外に残る文言が provider、model、schema、job の名前と値、service の設定の値、`lang` 属性を付けた言語の名前だけであること。component が自分で書いた文言は、言語を問わずここで見つかります
- source と `index.html` に日本語が無いこと

## schema の fixture

`src/fixtures/` の JSON は、次の route に対する実際の出力を保存したものです。採取は local の `create_app` と `TestClient` で行い、provider の API は呼んでいません。

| file | provider | model |
|---|---|---|
| `fal-image.json` | fal | alibaba/qwen-image-3/text-to-image |
| `fal-edit.json` | fal | alibaba/qwen-image-3/edit |
| `openai-text.json` | openai | gpt-6.2-astra |
| `openai-decisions.json` | openai | gpt-6-luna |

採取する route は `GET /api/providers/{provider}/schema?model={model}` です。schema が変わった時はこの出力から fixture を採取し直します。test は fetch だけを模擬し、form、部品、state は実物を使います。

`nullable-parameters.json` は、gemini の Seed と Aspect Ratio と同じ `anyOf` の形と、`gemini-3-pro-image` の Thinking Level の実際の const と null の schema に、数値、text、boolean の欄を加えた回帰試験用の schema です。null を許す欄の表示、既定値、値の範囲と、job の復元・書き出し・送信を確かめます。

## 作り方の参照

- [rjsf の widget と field の拡張](https://rjsf-team.github.io/react-jsonschema-form/docs/advanced-customization/custom-widgets-fields/)。この repository は安定版の 6.11.1 を使い、インストールした package の型と実装で API の形を確かめています。
- [Base UI の Select](https://base-ui.com/react/components/select)
- [React Router の宣言の形の route](https://reactrouter.com/start/declarative/routing)。version は filmstrip の frontend と同じ `^8.4.0` で、インストールした package の型で API の形を確かめています。
- [Vite の build の設定](https://vite.dev/config/build-options.html)
- [i18next の TypeScript の設定](https://www.i18next.com/overview/typescript) と [rjsf の文言の翻訳 (`translateString`)](https://rjsf-team.github.io/react-jsonschema-form/docs/api-reference/form-props#translatestring)。version は filmstrip の frontend と同じ `i18next` 27.2.2、`react-i18next` 18.0.3 で、インストールした package の型と実装で API の形を確かめています。

server の起動と WebUI の build の手順は [repository の README](../README.md) にも記載しています。
