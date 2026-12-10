# gevanni Playground

Playground is a React UI that calls gevanni's REST API through `/api/` on the same origin. It supports provider and model selection, parameter entry, input file uploads, generation, trial history, artifact previews and downloads, and job JSON export.

## Development

Start `gev serve --root <working directory>` from the repository root, then run the following commands in `webui/`. Vite proxies `/api` to `http://127.0.0.1:8000` and returns `index.html` for other paths (`/models`, `/settings`, `/models/...`, and `/jobs/...`). Follow the repository's development instructions when starting a server that needs secrets.

```sh
npm ci
npm run dev
```

```sh
npm test
npm run build
```

`build` runs TypeScript type checking and a Vite build, replacing the contents of `../src/gevanni/server/webui/`. Commit these built files together with the source changes. `node_modules/` is not tracked. `gev serve` serves the WebUI bundled in the package; Node.js is not needed at runtime.

Before publishing, run `python scripts/check_webui.py` from the repository root. It rebuilds in a temporary directory and checks that filenames and bytes match the bundled WebUI. It returns exit code 1 on a mismatch without changing the bundled files.

## Screens and navigation

Playground opens five screens by URL (spec SP-GEVANNI-128 and 135). Navigation uses `react-router`, as in filmstrip, with route definitions in `routes.ts`. Direct navigation and reloads open the same screen, and browser Back and Forward navigate through previous screens.

| URL | Screen |
|---|---|
| `/` | Home. Job history across all providers and models appears as thumbnails on the left; a search field linking to Models and recently used models appear on the right. |
| `/models` | Models. Shows models across all providers, with a search field, provider filter chips, and provider groups (SP-GEVANNI-135). |
| `/settings` | Settings. Shows and edits the display language and the service's store location (SP-GEVANNI-140). |
| `/models/<provider>/<model>` | Model. Trial history for the provider and model appears on the left, with a job editor for that model on the right. |
| `/jobs/<job ID>` | Result. Submitted settings, task statuses and artifacts, and job actions appear on the left; an editor populated with that job's submitted settings appears on the right. |

Model IDs are placed in paths unchanged, including any `/` characters (`/models/fal/kotoba-technologies/kotoba-stt/v1/speech-to-text`). URLs for missing providers, models, or jobs, and URLs that match no screen, show a not-found message and a link to Home.

Every screen has a menu on the left, structured like filmstrip's sidebar (SP-GEVANNI-135). It contains a logo linking to Home and entries for Home (`/`), Models (`/models`), and Settings (`/settings`), with filmstrip's selection line marking the current entry. Model and result pages belong under Models and mark that entry. Entries are listed in `MENU_ITEMS` in `Menu.tsx`. Below 700px, a menu button in the top bar replaces the sidebar and opens a menu from the left, like filmstrip's navigation drawer. Selecting an entry navigates to that screen and closes the menu.

Home, model, and result pages follow filmstrip's asset detail layout. At desktop widths, results appear in a left area using the Stage color, while controls appear in a right inspector using the Panel color. The inspector stays at the viewport height, with Generate always at the bottom of the editor. The top bar shows the current provider / model / job location. Below 700px, the top bar contains the menu button and logo, and a switch in the bar selects which side to show. Models, Settings, and not-found screens use the full width without splitting into two sides, including at narrow widths.

- The right side of Home contains a search field linking to Models filtered by the entered query (`/models?q=<query>`) and recently used models. From the job history loaded by Home, the WebUI counts jobs per model and finds the last-used time (the service's job acceptance time). It shows up to 8 models, most recent first. Each opens its model page. Home does not show a provider-by-provider model index.
- Models derives each model's job count and last-used time from the REST job list (`GET /api/jobs`) and shows them in each row. Provider groups are ordered by their models' most recent use, followed by unused providers in REST API order. Rows within groups follow the same ordering: most recent first, then unused models in API order. Groups start collapsed. When a search query or provider chip is active, only groups with matching models are shown and expanded.
- Model search requires every query term to occur in the provider name or model ID (“fal edit” finds fal edit models). Multiple provider chips can be selected to restrict results to those providers. Search terms and selected chips are stored in the URL as `q` and `provider`, preserving filters across reloads and browser Back.
- When the REST provider list returns `credentials` with `configured: false` for a provider, the WebUI disables Generate in that provider's model and result page editors and explains at the bottom that its credentials are not configured in the service (SP-GEVANNI-138). Export JSON remains available. Missing credentials are also indicated in Models rows and groups and in Home's recent models. If the service returns no `credentials`, or omits a provider from `credentials`, the WebUI treats that provider as configured and submits jobs as before.
- Home thumbnails load only the JPEG thumbnail generated by the REST API for a job's first image artifact (`/api/jobs/<job ID>/tasks/<task number>/artifacts/<number>/thumbnail`), without loading the original artifact bytes (SP-GEVANNI-141). If no thumbnail is available, the tile shows that it is an image artifact and displays job status. Video, audio, JSON, and jobs without artifacts also show their type and status. Result pages show original images. Each thumbnail opens the job's result page.
- Model history loads the REST job list filtered by `provider` and `model` (SP-GEVANNI-130). Open result opens that trial's result page; Reuse settings opens the job's result page and fills the editor with its settings.
- On opening a result page, its editor shows the job's submitted model, parameters, input descriptors, generation count, concurrency, and matrix. Clicking Generate with those settings or edited values creates a new job and opens its result page. The original job is unchanged. The editor shows schema defaults, so parameters omitted by the original job are submitted with explicit default values.
- At narrow widths, model pages initially show the editor, while result pages initially show results. Reuse settings switches to the editor; generation acceptance switches to results.
- Like filmstrip's account settings, Settings places each setting in a separate Panel-colored section. The WebUI reads `GET /api/settings` on startup and whenever Settings opens, and sends only changed settings with `PUT /api/settings` (SP-GEVANNI-139). Reading on every Settings visit means opening it after a service restart shows the newly active store. If settings cannot be read, including from a service without `/api/settings`, Settings shows the failure and its reason, while other screens remain usable in English.
- Display language can be selected from languages with dictionaries and “Not set”; selections are saved immediately. Languages use their own names (`Intl.DisplayNames`) with a `lang` attribute. A saved language without a dictionary is still shown as selected.
- Store settings show the active location, its selection source (`gev serve --store-dir`, a location saved in Settings, or the default), and the saved location. The UI always explains that saved locations take effect on the next service start and that artifacts and inputs found only in the previous store are unavailable until copied to the new one. If the saved and active locations differ and the next startup will change the location, the UI says so. When `--store-dir` determines the location, it explains that the saved location has no effect. The WebUI does not validate path syntax itself; if the service returns HTTP 422, it shows the reason below the input.

Each trial shows status, acceptance time, model, submitted settings, and actions in a left column, with artifacts grouped by task on the right. Submitted settings use filmstrip's selection line to mark parameters that differ from the previous trial for the same provider and model, and show the number of changed parameters.

## Components and data

- `App.tsx`: router and routes for the five screens. `routes.ts` defines paths, maps Models filters to URLs, and constructs model and job URLs.
- `Screen.tsx`: shared sidebar, bar, current location, and narrow-screen switching. `Menu.tsx` contains the logo, menu entries, desktop sidebar, and narrow-screen drawer.
- `catalog.tsx`: loads provider and model lists and provider credential availability from the REST API once per App and shares them across screens. `Credentials.tsx` marks providers without credentials.
- `usage.ts`: functions counting model jobs and last-used times from job lists, and the hook that loads jobs for Models.
- `HomePage.tsx`, `JobTiles.tsx`, `RecentModels.tsx`: Home, the job thumbnail grid, and Home's right-side search and recently used models.
- `ModelsPage.tsx`: Models screen.
- `settings.tsx`: loads service settings within App, shares them across screens, and saves changes. After loading settings or saving the display language, it calls `setDisplayLanguage` to match the saved language. Only the latest-started load or save response is applied, so stale responses do not overwrite newer values. `SettingsPage.tsx` implements Settings.
- `ModelPage.tsx`: model screen, opened after verifying that the provider and model exist in the catalog.
- `JobPage.tsx`: result page.
- `NotFound.tsx`: missing URL display. `ModelName.tsx` de-emphasizes the owner prefix (`kotoba-technologies/`) in model IDs.
- `useJobDraft.ts`: job form state for one provider and model, REST validation before submission, and submission. The browser has no independent job validation rules. Jobs for providers without credentials are not submitted.
- `JobEditor.tsx`: editor. `SchemaForm.tsx` delegates JSON Schema interpretation to rjsf and supplies Base UI widgets and templates.
- `RangeField.tsx`: the slider beside the number field for a number with a range (`rangeOf` decides which fields take it, `slideTo` places a slider movement on the step grid, `RangeWidget` draws the field). `SchemaForm.tsx` uses it for every numeric field that `rangeOf` accepts.
- `useTrials.ts`: loads all jobs, jobs for one provider and model, or one job. It reloads history from API lists and details on initial load, manual refresh, accepted submissions, completed actions, and polling. New loads cancel older ones. If the latest display contains a `running` job, the same load repeats 1.5 seconds after completion. `interrupted` trials wait for the user to fetch or cancel.
- `types.ts`: types for form jobs, trials, generation results and artifacts, and service settings.
- `TrialHistory.tsx`: newest-first trial history and individual trial entries (`TrialEntry`). To add another presentation, pass the same data returned by `useTrials` to a new component.
- `TrialSettings.tsx`: submitted settings and differences from the previous trial for the same model.
- `Failure.tsx`: a task's failure and a failed cancellation, from the REST API's failure record (`error_payload` in `gevanni.server.failures`). It leads with the service's message, or with a dictionary title for a provider API error and an invalid job, then lists validation issues and every other field of the record under a dictionary name: last known status, request ID, HTTP status, error code, provider message, whether a retry may succeed, retry delay, transport failure kind, and operation. A field the WebUI does not know is listed under the service's own name. A failure after the provider accepted the generation shows the failure that caused it below a Cause heading, in the same form. Field values and messages are shown unchanged, and long values wrap within the task's column.
- `status.ts`: maps job and task statuses to dictionary status keys and filmstrip status color roles. Service statuses absent from the mapping are shown verbatim.
- `ArtifactView.tsx`: image, video, audio, JSON, and download display. Downloads use the file response's Blob unchanged.
- `download.ts`: serializes REST job mappings as JSON for export. Forms and history use the same function.
- `src/ui/`: shared Base UI components (`Button`, `IconButton`, `Controls`, `Display`, `Icon`), width detection (`isMobile` in `mobile.ts` and the same `useMobile` as filmstrip), the gevanni logo mark (`BrandMark`), and CSS. As in filmstrip, `Button` acts as a link when given a React Router `Link` through `render`. The mark is an open loop representing repeated trials, closed by a dot representing the artifact; it can also read as a G. It shares only the teal-to-orange colors and line weight with filmstrip, without filmstrip's tilted square frame. The first part of `tokens.css` uses the same values and names as filmstrip's `frontend/src/shared/ui/tokens.css`; the second part contains Playground-specific values. gevanni does not bundle IBM Plex Sans JP, so the latter part adds Hiragino Sans to `--font-ui` fallbacks for weights 500 and 600 on Apple devices. Component shapes and colors follow filmstrip's `shared/ui/ui.css`.

`SchemaForm.tsx` converts `anyOf` combining null and one value type to `type: [<type>, "null"]` in a copy of the schema passed to the form. The same schema is used for rjsf default computation so field defaults match job values. Enums gain a null option (“Not set” in English); a const combined with null becomes an enum offering that value and null. Clearing a number or text field returns null. The original REST API schema and job format are preserved. Multi-type `anyOf` and `oneOf`, and const without null, use rjsf's existing rendering.

For nullable arrays, automatic insertion of items to satisfy `minItems` is disabled. Removing the last item returns null, so an empty field can remain unspecified even for arrays with `minItems: 1`.

A number or integer field whose schema has both bounds (`minimum` or `exclusiveMinimum`, and `maximum` or `exclusiveMaximum`) with at most 1000 steps between them takes a slider at the left of its number field (issue #56). An integer field with 8 or fewer values, a field with numeric choices (`enum`), and a field with one bound or none keep the number field alone. The schema decides this; field names play no part.

- The step is `multipleOf`, 1 for integers, or one hundredth of the width rounded down to a power of ten (0.1 for 0.92 to 15). A slider movement lands on the multiples of the step and stops at the bounds. An exclusive bound stops the slider one step inside it, and the scale under the track shows it as `> 0` or `< 15`.
- The number field keeps what was typed, a value outside the range included, and the REST API's validation message appears under the scale. It has no stepper buttons.
- The schema default is a mark across the track. A drag that comes within 2% of the slider's width of the default stops on it; keys and track presses do not. While the value differs from the default, the heading row shows Reset, marked with the selection line, which returns the field to the default.
- A nullable field has a switch in its heading row. While it is unset the track is dashed without a thumb and the number field shows Not set. Turning the switch on sets the last value, the default, or the middle of the range; turning it off, or clearing the number field, sets null. Pressing the track also sets a value.
- An integer field of at most 20 values marks each value under the track.
- The slider and the switch use filmstrip's shared `.ui-slider` and `.ui-switch` (Base UI Slider and Switch). Each is a Base UI Field of its own, so that it does not take the number field's id.

## Text and display language

UI text comes from per-language dictionaries through `i18next` and `react-i18next`, as in filmstrip (spec SP-GEVANNI-131 and 132). Components reference dictionary keys with `t` from `useTranslation` rather than writing UI text directly. The initial dictionaries contain English only.

- Dictionaries live in `src/i18n/locales/<language>/<namespace>.json`. As in filmstrip's `src/shared/i18n/locales/`, filenames define namespaces and directories define languages; `src/i18n/index.ts` loads all files together. Adding the same set of files in a new directory adds a language.
- There are three namespaces. `ui` contains shared `src/ui/` component text and uses the same keys as filmstrip's `ui` (such as `actions.choose`). `playground` contains menu and screen text; `schemaForm` contains schema-generated form text. `schemaForm.rjsf` contains all rjsf-generated strings (`TranslatableString`, including union option names such as “Option 1”) under their rjsf names, and `SchemaForm.tsx` passes them to rjsf's `translateString`.
- `setDisplayLanguage` in `src/i18n/index.ts` is the only function that changes the display language. `settings.tsx` calls it with the service's saved language, or null when unset (SP-GEVANNI-140). English is used when no language is selected, when the saved language has no dictionary, or when a key is missing in the selected language. The WebUI also uses English until service settings arrive after startup.
- `src/i18n/format.ts` formats dates and times in the display language. Formats follow filmstrip's `formatDate` and `formatDateTime`; trial times include seconds. The `<html>` `lang` attribute also follows the display language.
- Model IDs, provider names, schema-generated field names and descriptions, job values, and service error messages are shown unchanged without translation.
- `src/i18n/i18next.d.ts` derives key types from English dictionaries so `tsc` rejects keys absent from them. filmstrip generates the same declaration with `i18next-cli`; gevanni uses the dictionary JSON types directly. `src/i18n/typecheck.ts` verifies on every build that unknown dictionary keys fail type checking.

Tests verify the following (`src/i18n/i18n.test.tsx`):

- The menu and all five screens show English dictionary text.
- No unknown dictionary keys are requested. `src/testI18n.ts` collects missing keys, and `src/testSetup.ts` checks that the collection is empty after every test.
- A language dictionary with only some keys falls back to English for missing keys while formatting dates in that language.
- Every screen, missing-provider-credential display, and Settings state is opened using a test language (`en-XA`) that wraps every dictionary string in ⟦ ⟧. Text remaining outside those markers must be provider, model, schema, or job names and values, service setting values, or language names with a `lang` attribute. This finds text written directly in components regardless of language.
- Source files and `index.html` contain no Japanese text.

## Schema fixtures

JSON files in `src/fixtures/` record actual output from the route below. They were collected with a local `create_app` and `TestClient`, without calling provider APIs.

| File | Provider | Model |
|---|---|---|
| `fal-image.json` | fal | alibaba/qwen-image-3/text-to-image |
| `fal-edit.json` | fal | alibaba/qwen-image-3/edit |
| `openai-text.json` | openai | gpt-6.2-astra |
| `openai-decisions.json` | openai | gpt-6-luna |

The route is `GET /api/providers/{provider}/schema?model={model}`. Recapture fixtures from this output when schemas change. Tests mock only fetch; forms, components, and state use real implementations.

`nullable-parameters.json` is a regression fixture combining the same `anyOf` structure as Gemini Seed and Aspect Ratio, the actual const-and-null schema of `gemini-3-pro-image` Thinking Level, and additional number, text, and boolean fields. It checks nullable field rendering, defaults, value ranges, and job restoration, export, and submission.

## Implementation references

- [rjsf custom widgets and fields](https://rjsf-team.github.io/react-jsonschema-form/docs/advanced-customization/custom-widgets-fields/). This repository uses stable version 6.11.1; API shapes have been checked against the installed package's types and implementation.
- [Base UI Select](https://base-ui.com/react/components/select)
- [React Router declarative routing](https://reactrouter.com/start/declarative/routing). The version is `^8.4.0`, matching filmstrip's frontend; API shapes have been checked against the installed package's types and implementation.
- [Vite build options](https://vite.dev/config/build-options.html)
- [i18next TypeScript configuration](https://www.i18next.com/overview/typescript) and [rjsf translation (`translateString`)](https://rjsf-team.github.io/react-jsonschema-form/docs/api-reference/form-props#translatestring). Versions match filmstrip's frontend: `i18next` 27.2.2 and `react-i18next` 18.0.3. API shapes have been checked against the installed package's types and implementation.

Server startup and WebUI build instructions are also in the [repository README](../README.md).
