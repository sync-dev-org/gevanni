# gevanni Playground

Playground は gevanni の REST の API を同じ origin の `/api/` から呼ぶ React の画面です。provider と model の選択、parameter の入力、入力ファイルの upload、生成、試行の履歴、生成物の表示と download、job の JSON の書き出しを扱います。

## 開発

repository の root で `gev serve --root <作業 directory>` を起動し、次の command を `webui/` で実行します。Vite は `/api` を `http://127.0.0.1:8000` に proxy します。秘密値が必要な server の起動は repository の development に従います。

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

## 部品と data

- `App.tsx`: provider、model、job の form と送信前の REST の検証。`SchemaForm.tsx` は rjsf に JSON Schema の解釈を任せ、Base UI の widget と template を渡します。browser に独自の job の検証規則は置きません。
- `useTrials.ts`: 初回、手動の更新、送信の受理後、操作の完了後、polling の全てで、API の一覧と詳細から履歴を読み直します。新しい読み込みは古い読み込みを止めます。最新の表示に `running` がある時は、読み込みの完了から 1.5 秒後に同じ読み込みを行います。`interrupted` の試行は利用者の取得と取消を待ちます。
- `types.ts`: form の job、試行、生成ごとの結果と生成物の型。
- `TrialHistory.tsx`: 試行を新しい順に縦に表示する部品。別の見せ方を足す時は、`useTrials` が返す同じ data を新しい部品へ渡せます。
- `ArtifactView.tsx`: 画像、動画、音声、JSON と download。download には file の応答の Blob をそのまま使います。
- `download.ts`: REST に送る job の mapping を JSON にして書き出します。form も履歴も同じ関数を使います。
- `src/ui/`: Base UI の共通部品と CSS。`tokens.css` の値と命名は filmstrip の `frontend/src/ui/tokens.css` に合わせています。利用できない font は OS の sans-serif へ fallback します。

`SchemaForm.tsx` は、null と一つの型を組み合わせた `anyOf` を、form に渡す schema のコピーで `type: [型, "null"]` に変換します。rjsf の既定値の計算にも同じ schema を渡すため、欄の既定値と job の値が対応します。enum には null の選択肢「未指定」を加え、null と組み合わせた const もその値と「未指定」を選べる enum に変換します。数値や text の欄を空にすると null を返します。元の REST の API の schema と job の形式は保持し、複数の値の型を持つ `anyOf` と `oneOf`、null を伴わない const は rjsf の既存の描き方を使います。

null を許す配列では、rjsf が `minItems` に合わせて要素を自動追加する動作を抑えます。配列の最後の要素を削除すると null を返すため、`minItems: 1` の配列でも空の欄を未指定のまま扱えます。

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
- [Vite の build の設定](https://vite.dev/config/build-options.html)

server の起動と WebUI の build の手順は [repository の README](../README.md) にも記載しています。
