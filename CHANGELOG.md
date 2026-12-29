# Changelog

## 1.12.0

### Features

- `gev fal` accepts 14 more models:
  - Seedance 2.6 Flash: `bytedance/seedance-2.6/flash/text-to-video`, `image-to-video`, and
    `reference-to-video`
  - Kling 4.5 Preview from reference images: `kling/v4.5-preview/reference-to-video`
  - Tripo H3.5: `tripo3d/h3.5/text-to-3d`, `image-to-3d`, and `multiview-to-3d`
  - Mirelo SFX 2.1: `mirelo-ai/sfx2.1/text-to-audio`, `video-to-audio`, and `video-to-video`
  - Mureka 9.6: `mureka/v9.6/generate/song` and `mureka/v9.6/generate/instrumental`, both
    with the `ui.input_choices` hint
  - Ideogram 4.6 Layerize, which splits an image into layers: `ideogram/v4.6/layerize`
  - Topaz Bit Depth: `topaz/bit-depth/video`
- `gev topaz` accepts `topaz/hyperion-3-bit-depth`, its `/express` ID, and
  `topaz/denoise-max`.
- The Seedance 2.6 rule that requires a reference video for editing and extending now reports
  `rule_kind: "requires"`. Its location and message did not change.
- Kling errors about an `@Image` or `@Element` number that has no entry now say that numbers
  start at 1.

## 1.11.0

### Features

- `matrix_axes` can change a field that `parameters` does not contain. A `null` axis value keeps
  the value from `parameters` if present and leaves the field unset otherwise. Models that
  reject unknown fields still reject a misspelled axis field that has a value before anything
  is sent, and the issue is now located at the cell and the field, for example
  `cells / 1 / imag_size`. Jobs that already write the field in `parameters` behave as before.

## 1.10.0

### Features

- 32 more models have the `ui.input_choices` hint in their parameter schemas, 56 in total. The
  hint names the fields to choose from and says whether at least one or exactly one needs a
  value. The new models are Nano Banana edits, FLUX 3.1, PixVerse V7, H3 Max, Luma Ray 3.2,
  Motion to Code, and Mureka models of `gev fal`; reference-to-video and Happy Wan
  image-to-video models of `gev higgs`; and `text_to_image/nano_banana_3` and
  `text_to_music/eleven_music_v2_5` of `gev runway`. Validation and the values sent to
  providers did not change.

## 1.9.0

### Features

- Parameter schemas of 24 models tell which fields to choose from when no single field is
  required. The top-level `ui.input_choices` list names the fields and says whether at least
  one (`at_least_one_of`) or exactly one (`exactly_one_of`) needs a value, for example `image`
  or `images` for GPT Image edits. It covers the GPT Image edit models of `gev openai` and
  `gev litellm`, the Topaz video `/express` models, `alibaba/happy-wan/image-to-video`, and
  `meshy/n1/retexture`. A model without the hint leaves its choices unspecified. The hint does
  not change validation or the values sent to providers.

## 1.8.0

### Features

- Cross-field validation issues can name the kind of rule that failed. `ValidationIssue`
  has an optional `rule_kind`: `conflict`, `requires`, `at_least_one_of`, `exactly_one_of`,
  or `all_or_none`. REST and SSE include `rule_kind` only on issues that have one. Locations
  and messages did not change, and many rules still report no kind.
- Parameter schemas mark the media kinds that selected fields accept with `ui.media`, a list
  of `image`, `video`, `audio`, `3d`, and `document`. The hint covers the source fields of
  `gev topaz`, `gpt-transcribe`, and fal.ai fields whose names do not tell the kind, such as
  `model_url` and `file_url`. A field without the hint leaves its kinds unspecified. The hint
  does not change validation or the values sent to providers.

## 1.7.0

### Changes

- `gev topaz` no longer accepts `topaz/starlight-sharp`, `topaz/starlight-hq`, and their
  `/express` IDs. Topaz Labs will retire both models no sooner than January 1, 2027, and
  requests to retired models fail. `gev topaz validate` and `gev topaz run` reject these IDs
  as unknown models before anything is sent.
- Migration: use `topaz/starlight-2.7` or `topaz/starlight-2.7/express`, which Topaz Labs
  recommends as the replacement. Results and prices can differ, so try it on your own
  footage first.

## 1.6.0

### Changes

- Generations that the provider cut short keep the output it returned, with the
  `incomplete` status. Artifacts from Gemini Interactions, litellm Omni, OpenAI Responses,
  and Agent Platform Lyria 3 were lost before. `gev run` saves them and still exits with 2.
  If the provider returned a request ID, `gev PROVIDER retry` recovers them without a new
  generation.
- `gev vertex-ai` reports `incomplete` instead of `completed` when Agent Platform returns
  an image or speech but stopped at a token limit or in content moderation. The artifacts
  are still delivered, and `provider_status` keeps the provider's reason.
- Migration: upgrade gevanni-webui to 0.12.0 or later first, because older versions do not
  save the artifacts of `incomplete` tasks. A program with its own result sink now also
  receives `incomplete` results; read `result.status` instead of treating every delivery as
  completed. A job with an `incomplete` task can be `failed` and still hold artifacts.

## 1.5.0

### Features

- Failures tell when the provider is known not to have accepted the generation:
  `generation_not_accepted` is `True` on `gevanni.core` exceptions and `true` in a task's
  `error` over REST and SSE. When it is false or absent, the provider may have accepted
  the generation. `gev PROVIDER retry` uses it to suggest submitting the job again.

### Fixes

- When a cancellation or generation fails after the provider accepted it, `gev` and
  `ServiceError` say what was accepted as well as why it failed, instead of only the
  later failure.
- `gevanni-background` keeps running and keeps its old logs when another program has
  `serve.log` open as the log reaches its size limit. It rotates the log once the file
  is released.
- `gev PROVIDER retry` warns that submitting the whole job again also reruns its other
  tasks, including completed ones.

## 1.4.0

### Changes

- `gevanni serve` refuses to start when another server is using its cache directory, and
  exits with code 1. To run two servers, give each its own `--root` or `--cache-dir`.
- When Agent Platform returns no image or speech, `gev vertex-ai` reports a refusal by
  content moderation as `rejected` and a generation cut off at a limit as `incomplete`,
  instead of failing with "completed without model media output". The provider's reason
  is kept in `provider_status`, and `gev` exits with 2 instead of 1.
- `gev vertex-ai` and `gev litellm` report Omni videos blocked by content moderation as
  `rejected`, as `gev gemini` does. All three also recognize `language`, `spii`,
  `image_safety`, `image_prohibited_content`, `image_recitation`, and `image_other`.
- `gev fal` rejects more jobs before submission, following fal.ai's current schemas:
  Kling O3 and V3 `multi_prompt` shots over 512 characters or 15 seconds in total,
  `multi_prompt` combined with `shot_type: intelligent` or `end_image_url`, and Nano
  Banana Pro edits without `image_urls`, `history`, or `context`.
- `gev runway` rejects Tripo H3.1 jobs that set `faceLimit` above 1,500,000 with standard
  geometry, and Muse Image 2 reference images that share a `tag`.

### Features

- `gev higgs` accepts Muse Image 2.0 (`meta/muse-image-2.0/text-to-image` and
  `meta/muse-image-2.0/edit`) and Muse Video 2.0 (`text-to-video`, `reference-to-video`,
  `edit`, and `extend` under `meta/muse-video-2.0/`).
- `gev runway` accepts Tripo H3.5 (`text_to_mesh/tripo3d_h3_5` and
  `image_to_mesh/tripo3d_h3_5`), with `extreme` texture quality, `upscale`, and up to
  5,000,000 faces with detailed geometry.
- `text_to_video/muse_video_2` accepts `referenceVideos` and `referenceAudio`, up to five
  of each. `topaz/standard-2` accepts `subject_detection`, `face_enhancement`,
  `face_enhancement_strength`, and `face_enhancement_creativity`; set `face_enhancement`
  to `false` to turn off face enhancement, which Topaz applies by default.
- `google/nano-banana-3/edit` accepts `image_size`. Nano Banana 2 edits accept `history`
  or `context` without `image_urls`. `flux-video-upscale` scales up to 5x, or 3x when
  `creativity` is 0. `prompt_expansion_mode` is optional for H3 Max.
- Programs that embed `gevanni.server` can call `input_reference_issues(provider, job)`
  to get the same locations and messages that the standard server returns for broken URLs
  and local file paths in a job, including values in `matrix_axes`.
- `write_contact_sheet` accepts images of different sizes and keeps their proportions.

### Fixes

- Starting a second server with the same cache no longer removes results that the first
  server is still saving. The server also starts when its cache contains an item with
  missing or unreadable metadata, and removes that item.
- `gev vertex-ai` no longer runs `gcloud` for each task when it reads the credentials that
  `gcloud auth application-default login` saved, so tasks start sooner.
- Failed Lyria 3 generations on `gev vertex-ai` keep the provider's error code and message.
- `gev run` and the client library's `iter_events` no longer fail when a job contains
  U+2028, U+2029, or U+0085.
- `gev PROVIDER retry` restores a missing artifact listed in `job.json` and updates its
  SHA-256. It no longer lists files that were never saved.
- `gev` connects to `localhost`, `127.0.0.0/8`, and `::1` without a proxy.
- `gev` no longer reports a saved result as a failure when the output encoding cannot
  represent a character. It prints the JSON with Unicode escapes instead.
- Generation records identify the input files of every Runway model and of `lyria-4` by
  SHA-256, filename, and MIME type, and a recovered Runway image embeds its original record.
- The server rejects a job containing an unpaired surrogate, such as half of an emoji,
  with the location of the text, instead of accepting a job whose status it cannot return.
- After `stop_submissions`, a Higgsfield generation that never reached the provider, or
  was refused with HTTP 429 or 503, is no longer sent again. The task ends with that error.
- `gev runway` accepts local `.mkv` and `.flv` videos. Topaz video models accept an
  uploaded `.flv` file.

## 1.3.1

### Fixes

- Downloads no longer stop 300 seconds after they start while data is still arriving.
  A download that receives no data for 60 seconds is retried.
- Status requests that get no response are retried after 60 seconds instead of failing
  after 300 seconds.
- When a provider accepts a cancellation but the generation's state cannot be read
  afterward, `gevanni.core` raises `AcceptedInteractionError` instead of `APIError`,
  and the REST error `type` becomes `accepted_interaction`. The error keeps the
  reference needed to check the generation again and the original failure in `cause`.
  Python programs that caught only `APIError` here should also catch
  `AcceptedInteractionError`.
- `gev openai` retries status requests that fail with HTTP 502 or 504. Requests that
  create a generation are still sent only once.
- `gpt-transcribe` accepts the same audio files whether they are given by path or
  uploaded, including uploads labeled `audio/wav`, `audio/mp3`, `audio/x-m4a`,
  `audio/x-flac`, or `audio/webm`, and uploaded `.mpga` files.
- The `gevanni-cli` package includes the MIT license text.

### Documentation

- The guide, the bundled Claude Code Skill, and `gevanni serve --help` match the actual
  behavior in six places, including the values a matrix axis needs in `parameters` and
  the input that `gev topaz estimate` takes. After updating `gevanni-cli`, run
  `gev skill install` again to update the Skill.

## 1.3.0

### Features

- Python programs can read a registered model's `output_modalities` from its
  `gevanni.core.Model` class to find models that produce images, videos, audio,
  3D assets, text, or data before submitting a job.

## 1.2.0

### Features

- `gev fal` accepts Kling 4.5 Preview (`kling/v4.5-preview/text-to-video`,
  `kling/v4.5-preview/image-to-video`, and `kling/v4.5-preview/draft-to-video`).
  Choose `480p` for Draft Mode, then pass the returned `draft_id` to
  `draft-to-video` before `draft_expires_at` to obtain the 1080p video.
  Image-to-video requires a starting frame and also requires a prompt when a
  last frame is supplied. Invalid prompts and missing inputs are rejected
  before submission, with the fix.

## 1.1.2

### Fixes

- `gev higgs` now returns an artifact only once when Higgsfield repeats the same HTTP
  or HTTPS URL in a response, preserving the order of its first occurrence.

## 1.1.1

### Fixes

- `gev fal` now returns an artifact only once when fal.ai lists the same HTTP
  or HTTPS URL in multiple output fields, preserving the order of its first occurrence.

## 1.1.0

### Changes

- Job files with a single leading UTF-8 byte order mark (BOM), such as those
  saved by Windows PowerShell 5.1, now work with `gev` and `gevanni.core`,
  and `gev <provider> retry` also accepts saved job records with a leading BOM.

## 1.0.0

### Features

- `gev openai` accepts `gpt-6.3-astra`, OpenAI's newest text model, for
  one-question jobs on the Responses API in background mode. It takes the same
  fields as `gpt-6.2-astra`. `gev litellm` does not offer it.
- `gev litellm` accepts GPT Image 2.6 (`gpt-image-2.6-sunburst` and
  `gpt-image-2.6-flare`), each also as an `/edit` model, with the same fields
  as in `gev openai`. The proxy must offer the model.
- `gev fal` accepts FLUX 3.1 (`blackforestlabs/flux-3.1/text-to-image`,
  `edit-image`, `text-to-video`, `image-to-video` and `reference-to-video`),
  Muse Image 2 (`meta/muse-image-2` and `meta/muse-image-2/edit`), Meshy 7.5
  (`meshy/v7.5/text-to-3d`, `image-to-3d` and `multi-image-to-3d`) and
  ElevenLabs (`elevenlabs/tts/eleven-v4`, `elevenlabs/tts/eleven-v4-turbo` and
  `elevenlabs/music/v2.5`). Each takes the fields, types, ranges and defaults
  of fal.ai's published schema, and jobs that break a documented condition are
  rejected before anything is sent, with the field location and the fix. An
  empty `voice` on the two speech models is rejected.
- `gev fal` accepts the video models Seedance 2.6
  (`bytedance/seedance-2.6/text-to-video`, `image-to-video` and
  `reference-to-video`), HappyWan (`alibaba/happy-wan/text-to-video`,
  `image-to-video`, `reference-to-video`, `edit-video` and `extend-video`),
  Muse Video 2 (`meta/muse-video-2/text-to-video`, `image-to-video` and
  `reference-to-video`) and PixVerse V7 (`pixverse/v7/text-to-video`,
  `image-to-video` and `reference-to-video`), with the fields of fal.ai's
  published schema. A HappyWan image-to-video job needs a first or last frame,
  and a PixVerse V7 reference-to-video job needs at least one image or video
  reference; such jobs are rejected before anything is sent, with the fix.
- `gev topaz` accepts the video models `topaz/starlight-2.7`,
  `topaz/starlight-fast-3` and `topaz/hyperion-3-hdr`, each also as an
  `/express` model, and the image models `topaz/wonder-4` and
  `topaz/standard-2`, with the fields of Topaz's model documents. The new
  video models keep the source frame rate (Hyperion 3 HDR also keeps the
  source size), so a job asking for a different output frame rate or size is
  rejected before anything is sent, with the fix; Hyperion 3 HDR with H.265
  takes the Main 10 profile. The new express models send the source frame
  count, frame rate and size that Topaz requires, read from a local video when
  they are not written. Wonder 4 and Standard 2 take a local file, a URL or an
  image ID, limit the output to 256 MP, and estimate costs with `gev topaz
  estimate`.
- `gev fal` lets `topaz/upscale/video/generative` choose Starlight 2.7 and
  Starlight Fast 3, and `topaz/sdr-to-hdr/video` choose Hyperion 3 HDR. The
  defaults stay Starlight Precise 2.6 and Hyperion 2.5.

### Changes

- Every model whose seed takes effect now gets an automatic seed: when a job
  omits `seed`, the server gives each task a different seed and records
  it, so a task can be repeated from its record. New in this version are the
  Gemini API image models except `gemini-2.5-flash-image`, Omni in `gev gemini`,
  `gev vertex-ai` and `gev litellm`, `lyria-002`, the Topaz Bloom models,
  Runway `text_to_image/gen4_image`, and the seeded fal.ai models added above.
  A job whose other fields rule out a seed, such as `lyria-002` with
  `sample_count`, gets none.
- The Topaz Bloom models no longer default to a fixed seed (2 for Bloom 2, 1
  for Creative and Realism). To keep the earlier result, write that value in
  `seed`.
- `gev fal` no longer offers `fal-ai/gemini-3.1-flash-tts`. fal.ai withdrew
  it on 2026-12-18; it still accepts requests but every result fails with
  "no longer available". A job naming it is now rejected before anything is
  sent, as an unknown model. Use `google/gemini-3.8-flash-tts` instead.
- `gev fal` no longer offers Meshy V7 text-to-3D and image-to-3D
  (`meshy/v7/text-to-3d` and `meshy/v7/image-to-3d`). fal.ai announced their
  retirement for 2026-12-31, and gevanni drops them ahead of that date. A job
  naming either is rejected before anything is sent, as an unknown model. Use
  `meshy/v7.5/text-to-3d` or `meshy/v7.5/image-to-3d` instead.
  `meshy/v7/retexture` stays.
- A Topaz video job whose local file cannot be read, or whose container
  cannot be told from the file name, is now rejected at `source_path` with the
  fix (use a readable video, or write `source_container`), without showing
  internal paths.

### Fixes

- Automatic seeds stay inside the range each model accepts. Jobs without a seed
  on Higgsfield's `higgsfield-ai/soul/standard`, `higgsfield-ai/soul/v2/standard`,
  `higgsfield-ai/soul/cinema`, `wan/v2.6/text-to-video` and
  `wan/v2.6/image-to-video` were almost always sent a seed above the model's
  maximum.
- `gev topaz` jobs on `topaz/bloom-2`, `topaz/bloom-creative` and
  `topaz/bloom-realism` that name the image with `source_url` or `source_id`
  now run. Topaz refused them with "Request must be multipart/form-data";
  gevanni now sends them as multipart, like local files.

## 0.65.0

### Features

- `gev gemini` accepts `lyria-4`, Google's Lyria 4 music model on the Gemini
  API. A job needs `prompt` and may add `reference_audio` (one instrumental WAV
  or MP3 file without vocals), `previous_interaction_id` (the interaction ID of
  an earlier `lyria-4` song, found as `request_id` in that job's `job.json`;
  the job then edits that song) and `output_format` (`mp3`, the default, or
  `wav` for 48 kHz stereo 16-bit audio). The artifacts are the audio and the
  text with the song structure and lyrics. `lyria-4` does not accept images; a
  job with `images` is rejected before anything is sent, with the field
  location. `gev vertex-ai`, `gev fal` and `gev litellm` do not offer
  `lyria-4`, because Agent Platform, fal.ai and the released LiteLLM do not
  offer it publicly yet.
- `reference_audio` of `lyria-4` takes a file named `.wav` or `.mp3` whose
  content is WAV or MP3. Other files, MP2 included, are rejected before
  anything is sent. An empty `previous_interaction_id` is rejected.

### Changes

- A `gev gemini` job that the Gemini API blocks in content review is now
  reported as `rejected` instead of `failed`. This applies when the
  interaction fails with one of the error codes Google documents for content
  blocks (`prohibited_content`, `recitation`, `safety`, `blocklist`,
  `content_blocked`). The provider status `failed` is kept in the result.
  Other failures stay `failed`.

### Documentation

- The guide page for `gev gemini` lists `lyria-4` and describes its fields.

## 0.64.3

### Documentation

- The landing page and the guide have a new design. The landing page opens
  with one sentence on what gevanni does, numbered steps to start, and the six
  images of one real job on a strip of film. The guide keeps its text and
  examples and gains a navigation column, an "On this page" column and
  numbered sections. The fonts (Sofia Sans, Sofia Sans Extra Condensed and
  Martian Mono, SIL Open Font License 1.1) are served from the site. Package
  behavior does not change.

## 0.64.2

### Documentation

- The landing page and the guide are in English. Package behavior does not
  change.

## 0.64.1

### Documentation

- The README, the landing page and the guide list `gev litellm` last among
  the providers, in the guide navigation, the previous and next page links
  and the provider tables. Package behavior does not change.

## 0.64.0

### Features

- `gev runway` calls the Runway API. It accepts every task-creating endpoint
  in Runway's public OpenAPI that takes a model name or a recipe: images,
  video, audio, 3D meshes and recipes, 168 models in all. Each model ID is the
  endpoint path without `/v1/` followed by the Runway model name, such as
  `text_to_video/gen4.5` or `image_to_video/gen4.5`, and a recipe ID is its
  path, such as `recipes/product_ad`. Run `gev runway models` and
  `gev runway schema MODEL` to list the models and their fields. Each model has
  the fields, types, enums, ranges, defaults and required fields of its schema
  in the OpenAPI, and jobs that break the field combinations Runway documents
  are rejected before anything is sent. The server reads
  `RUNWAYML_API_SECRET` and, optionally, `RUNWAYML_BASE_URL`.
- `gev runway` uploads a local file named in a URI field to Runway as an
  ephemeral upload before it submits the job, and sends HTTPS URLs, data URIs
  and `runway://` URIs as written. Local files whose MIME type Runway's input
  guide does not list are rejected before anything is sent, with the field
  location.
- `gev runway` jobs report Runway's `PENDING`, `THROTTLED`, `RUNNING`,
  `SUCCEEDED`, `FAILED` and `CANCELLED` states as gevanni states. A failure
  whose `failureCode` is a safety code is reported as `rejected`. The estimated
  cost, cost and failure details are kept in the result metadata, and results
  Runway has accepted can be recovered with `gev runway retry`.
- Cancelling a `gev runway` job sends one `DELETE` only to a task that is still
  pending, throttled or running, and reports `cancelled` only after Runway
  reports the task as `CANCELLED`. When the state cannot be confirmed, it
  reports that the cancellation was requested and the state was not confirmed.
- The bundled Claude Code skill describes `gev runway`. Run `gev skill install`
  after upgrading `gevanni-cli`.
- The guide has a Runway page.

### Bug fixes

- Validation errors for fields that depend on another field no longer tell you
  to leave a field empty when doing so would still fail validation. For
  example, `recipes/multi_shot_video` with `mode: "custom"` and no `shots` now
  explains how to switch to `mode: "auto"` with `prompt`, or how to write
  three to five `shots`, instead of telling you to leave the required `mode`
  empty. The same correction applies to several `gev runway` image and video
  rules and to some `gev fal` models (Bria FIBO `style`, Luma Ray
  `end_image_url`, MiniMax `middle_frame_time` and Mureka `generate_end`).
  Which jobs are accepted or rejected does not change.

## 0.63.0

### New features

- `gevanni.server.serve` takes a keyword argument `use_uvicorn_log_config`
  (default `True`). Pass `False` to let Uvicorn's records go through the
  caller's Python logging configuration instead of Uvicorn's own console
  handlers.

### Bug fixes

- The Windows background service (`gevanni-background`, started by the
  gevanni-installer logon task) records Uvicorn's startup and access messages
  in `~/.gevanni/logs/serve.log` at their own level (INFO) instead of ERROR.
  Output written directly to standard output and standard error is still
  recorded at INFO and ERROR. Running `gevanni serve` in a shell prints the
  same console output as before.

## 0.62.0

### Breaking changes

- `gev topaz` video models, normal and Express, reject a `source_path` with
  no file before anything is sent, even when the job already gives the source
  metadata (`source_container`, `source_size`, frame count, frame rate and
  size). The error names `source_path` and asks you to correct the path.

### Bug fixes

- `gevanni.core` rejects a local input file that exists but cannot be opened
  for reading (for example mode `000`) before anything is sent, in every
  provider's local file fields: the Gemini API, Agent Platform, OpenAI and
  litellm file fields, `gev fal` and `gev higgs` URL or path fields, and
  `gev topaz` `source_path` for image and video models. The error names the
  field, including the list index, and asks you to grant read permission or
  write the path to a readable file.

## 0.61.0

### Breaking changes

- `gevanni.core` reads a job file through the path you give it, as `gev`
  does. When the job file is a symlink, relative paths in the job resolve
  from the directory that holds the symlink instead of the directory of its
  target. To keep reading inputs next to the target, pass the target's path or
  write absolute paths.
- `gevanni.core` and `gevanni.helper` take the MIME type of a local input from
  the name written in the job, as `gev` does. A symlink named `link.png` is
  read as PNG even when its target has another name or no extension. The bytes
  still come from the target file.

### Bug fixes

- `gev topaz` rejects a malformed `source_url` and a `source_path` with no
  file for `topaz/bloom-creative` and `topaz/bloom-realism` before anything is
  sent, with the field location, as it already did for `topaz/bloom-2`.

## 0.60.0

### Breaking changes

- `gev`, `gevanni.core` and `gevanni.helper` read a `~` in a local media path
  by one rule for every provider: text that starts with `~` expands to a home
  directory, and any other text is a path relative to the job. In the Gemini
  API, Agent Platform, OpenAI, litellm and Topaz fields, `gevanni.core` now
  expands `~/file.png`, and `~name/file.png` names the home of the user
  `name`. To read a directory named `~name` next to the job, write
  `./~name/file.png`.

### Bug fixes

- `gev` reads `./~name/file.png` as a path relative to the job instead of the
  home of the user `name`, as `gevanni.core` does.

## 0.59.0

### Breaking changes

- `gev gemini` rejects more than 14 reference images for
  `gemini-nano-banana-2.1`, `gemini-3.1-flash-image` and `gemini-3-pro-image`
  before anything is sent. Keep `images` at 14 files or fewer.
- `gev vertex-ai` rejects more than 10 videos for `gemini-nano-banana-2.1`,
  `gemini-3.1-flash-image` and `gemini-3.1-flash-lite-image`, and rejects the
  `jailbreak` safety category for its image models other than
  `gemini-nano-banana-3`. Agent Platform's jailbreak classifier does not cover
  image models; remove `jailbreak` entries from `safety_settings`.
- `gev fal` requires at least one entry in `image_urls` for
  `google/nano-banana-lite/edit`, and accepts at most 14 for
  `google/nano-banana-2.1/edit`, as fal.ai documents.
- `gev litellm` reports a reference image count outside 1 to 16 for the
  Nano Banana edit models as one error on `image`, with Pydantic's list length
  message. The schema now declares `minItems: 1` and `maxItems: 16` for the
  list form of `image`.
- `gev fal` and `gev higgs` reject a malformed HTTP(S) URL in a media field,
  such as one with a non-numeric port or a space in the host, before anything is
  sent. Correct the URL, or upload the file and use the returned input.
- `gev topaz` rejects a Bloom 2 `source_path` that does not point to a readable
  local file, and a malformed HTTP(S) URL in Bloom 2 `source_url` or Express
  `source_external.presigned_url`, before anything is sent. Write a public URL in
  `source_url` instead of `source_path`.

### Bug fixes

- `gev` treats `HTTP://` and `HTTPS://` URLs in any letter case as public URLs
  and sends them as written. A local file whose path matches a public URL no
  longer replaces the URL.
- A local media path that cannot be read (a looping symlink, a file name that is
  too long, or a `~user` home that does not exist) is reported as a validation
  error on its field, with the list index, for `gev fal`, `gev higgs`,
  `gev gemini`, `gev vertex-ai`, `gev openai` and `gev litellm`, instead of a
  Python `RuntimeError` or `OSError`.
- The standard server tells you to correct a malformed URL instead of asking you
  to upload it, including in matrix values.
- When `gevanni.core` or the standard server reads local paths in a job,
  `./~name/file.png` is read as a path relative to the job. Only the fal.ai and
  Higgsfield fields expand a home directory, and only for text that starts with
  `~`. The `gev` command resolves local paths itself before uploading them, so
  this rule does not change how `gev` reads `~`.

## 0.58.0

### Features

- `gev higgs` calls the Higgsfield API. It accepts every image and video
  generation endpoint in Higgsfield's Model API Reference, and each model ID is
  the endpoint path, such as `bytedance/seedance-2.5/text-to-video`. Run
  `gev higgs models` and `gev higgs schema MODEL` to list the endpoints and their
  fields. The server reads `HF_KEY` (`<key-id>:<key-secret>`) and, optionally,
  `HIGGSFIELD_BASE_URL`.
- `gev higgs` uploads a local file named in a URL field to Higgsfield before it
  submits the job, and sends public URLs as written. Local files whose MIME type
  Higgsfield's upload does not accept are rejected before anything is sent.
- `gev higgs` jobs report Higgsfield's `queued`, `in_progress`, `completed`,
  `failed`, `nsfw` and `canceled` states as gevanni states, can be cancelled
  while queued, and can be recovered with `gev higgs retry`.
- The bundled Claude Code skill describes `gev higgs`. Run `gev skill install`
  after upgrading `gevanni-cli`.
- The guide has a Higgsfield page.

## 0.57.0

### Breaking changes

- When a request fails, `gevanni_cli.Client` reports communication failures as
  `ServiceConnectionError`, unusable successful responses as
  `ServiceResponseError`, and unsuccessful HTTP statuses as `ServiceError`.
  Import all three from `gevanni_cli`. Replace `except httpx.RequestError`
  with `except ServiceConnectionError` for failures during transmission or
  receipt of a response.
  Replace `except json.JSONDecodeError` for malformed successful responses
  and `except ServiceError` for unexpected SSE media types with
  `except ServiceResponseError`. `ValueError` still catches
  `ServiceError` and `ServiceResponseError`. Handle `ServiceConnectionError`
  separately and resubmit only when `request_not_sent` is `True` for the
  submission itself. This flag applies to one HTTP request. If only
  `Client` shutdown fails, the original exception still propagates.
- Configure backends and proxies to honor `Accept-Encoding: identity`
  because `gevanni_cli.Client` now rejects encoded responses.

## 0.56.0

### Features

- `gemini-nano-banana-3` in `gev gemini` and `gev vertex-ai` accepts
  `background` (`auto`, `transparent` or `opaque`). A job with
  `background: "transparent"` returns a PNG with an alpha channel.
- The documentation site and the guide are published at
  https://sync-dev-org.github.io/gevanni/ and
  https://sync-dev-org.github.io/gevanni/guide/. The READMEs are shorter and
  point to the guide.

### Fixes

- `gemini-nano-banana-3` rejects jobs that the provider does not accept before
  sending them: more than 14 reference images in `gev gemini`, more than 10
  videos in `gev vertex-ai`, and the `jailbreak` safety setting in
  `gev vertex-ai`.
- fal's `google/nano-banana-3` and `google/nano-banana-3/edit` require
  `output_format: "png"` with `background: "transparent"`, and the edit model
  requires an image in `image_urls` when `mask_url` is set.
- The bundled Claude Code skill describes Nano Banana 3 for each provider.
  Run `gev skill install` after upgrading `gevanni-cli`.

## 0.55.0

### Features

- Google's Nano Banana 3 image model is available as `gemini-nano-banana-3`
  in `gev gemini`, `gev vertex-ai` and `gev litellm` (with
  `gemini-nano-banana-3/edit` for editing through litellm), and as
  `google/nano-banana-3` and `google/nano-banana-3/edit` in `gev fal`.
  `image_size` (and fal's `resolution`) accepts `8K` for this model. Run
  `gev skill install` after upgrading `gevanni-cli` to update an installed
  skill.

### Fixes

- The bundled Claude Code skill now says that a job with `matrix_axes` creates
  one task per cell and treats `iterations` as 1.

## 0.54.0

### Features

- The bundled Claude Code skill now explains Topaz `estimate` and `credits`,
  the optional `client_metadata` job field, and matrix axes that set several
  fields with `fields` and `value_set`. Run `gev skill install` after upgrading
  `gevanni-cli` to update an installed skill.

## 0.53.0

### Features

- Python applications can call `gevanni_cli.Client.upload_job_inputs` to
  upload a job's local files and get a new job ready to validate or submit.
  `gev` uses the same method.

## 0.52.0

### Features

- Python applications can call `JobService.stop_submissions(job_id)` to stop
  unsent tasks as `not_submitted`. The call returns a job snapshot without
  waiting for tasks to finish. Generations already started continue through
  result delivery.

### Bug fixes

- Topaz treats a whitespace-only `TOPAZ_API_KEY` as missing.

## 0.51.0

### Features

- `gev` now supports the standard server (`gevanni serve`) as a documented
  destination, alongside a gevanni-webui backend. With `gevanni[server]` and
  `gevanni-cli` from PyPI, set `GEVANNI_SERVER_URL=http://127.0.0.1:8716` to
  generate and save files. The READMEs, `gev --help`, and the bundled Claude Code
  skill describe this setup. Run `gev skill install` again to update the skill.
- The standard server keeps no durable job history. Its job IDs expire when the
  process stops, and artifact URLs last 24 hours. Use `gev <provider> retry` with a
  saved `job.json` or a provider reference to recover accepted results after a
  restart.

### Bug fixes

- `gev <provider> delete` no longer prints `Job deleted` when the server has no
  record to delete. Against the standard server it now says that no record was
  deleted because the server has no job history. The exit code is still 0.

## 0.50.4

### Bug fixes

- The REST and SSE responses of the public app factory (`create_app`) now list
  each attempt of a task separately in `attempts`, one entry per
  `identity.attempt_id`, in the order each attempt first appears. Each entry
  keeps its own events and reference. A task with one attempt, or with no
  events, returns the same response as before.

## 0.50.3

### Bug fixes

- `gevanni.core.input_mime` now identifies `.3gp` as `video/3gpp`, `.3g2` as
  `video/3gpp2`, `.apng` as `image/apng`, and `.jfif` as `image/jpeg`. A
  `.3gp` video in `videos` and a `.jfif` or `.apng` image in `images` now pass
  validation on `gev gemini` and `gev vertex-ai`.
- gevanni now uses the same extension-to-MIME table on every supported Python
  version (3.12 and later) and every OS. Reading the extension from a filename
  still follows the running Python's `mimetypes`. Extensions that Python 3.12
  did not know, such as `.jp2`, `.mkv`, `.mka`, `.flac`, and
  `.m4a`, are now identified on Python 3.12 too.
- Extensions that gevanni already identified keep the same MIME type, including
  `.wav` (`audio/x-wav`), `.avi` (`video/x-msvideo`), and `.rtf`
  (`application/rtf`).

## 0.50.2

### Bug fixes

- Topaz jobs that write to an S3 destination (`destination_external` with
  `bucket_name` and `key`) now return the receipt with the key exactly as the
  job wrote it, including `#`, `?`, `%`, spaces, and a leading `/`. Before
  this fix, a key such as `abc#2.mp4` or `abc?2.mp4` came back as `abc`. The
  same applies when the standard server recovers a finished generation from a
  typed reference whose `external_destination` is an `s3://` reference.
- Signed URL destinations (`presigned_url`) are handled as before.

## 0.50.1

### Bug fixes

- `xai/grok-imagine-image/v2.0/edit` now requires `image_urls` with one to five
  images. fal.ai rejects an edit without a reference image, and gevanni now
  rejects that job during validation instead of sending it.
- Optional fal.ai fields whose fal.ai schema does not accept `null` now reject an
  explicit `null` during validation, with the field's location in the error.
  Leave the field out of the job instead. This covers `loras` on MiniMax H3
  Image, `regions` on Krea V3 Edit, `image_labels` and the animation fields on
  Hyper3D, the reference URL fields on Gemini Omni Flash reference-to-video and
  Ideogram V4.6 Edit, `camera_trajectory` on MiniMax H3 Max camera controls, and
  `seed` and `resolution` on Bria Fibo 2. The standard server applies the same
  check before it assigns an automatic seed.
- `fal-ai/sam-3-1/image` accepts an explicit `null` for `point_prompts`, as
  fal.ai does.
- Jobs that leave these fields out send the same request to fal.ai as before.

## 0.50.0

### Breaking changes

- gevanni no longer lets applications register their own providers or models.
  `ProviderRegistry` is no longer exported from `gevanni.core`, and the object
  returned by `default_registry()` no longer has `register`. Remove the
  `registry` argument from calls to `provider_credentials`, `JobService`, and
  `create_standard_app`, and stop reading
  `JobService.registry`. `default_registry().all()` still lists the standard
  providers, and `provider_credentials(configs=...)` still reports their
  credential availability.
- `build_result_record`, `write_result_json`, and `embed_result_metadata` no
  longer take `model=`. They select the standard model from the record's model
  ID and provider name.

## 0.49.1

### Bug fixes

- fal.ai and Topaz HTTP failures whose error body carries a non-string `code`,
  `message`, or request ID (for example an object or a list) now raise
  `APIError` with the HTTP status and the retry classification preserved.
  Values of an unexpected type are left out, so `APIError.code` is a string, an
  integer, or `None`, and `APIError.message` and `APIError.request_id` are
  strings or `None`.

## 0.49.0

### Breaking changes

- Applications that write job records can use
  `Model.parameters_for_writeback(parameters, target="record")` to obtain an
  independent JSON copy with the declared fields omitted. For image metadata,
  pass `target="image"`. Use `Model.excluded_parameter_paths` to inspect the
  locations of omitted fields in a JSON mapping.
- Remove imports of `redact`, `redact_value`, `redact_result`, `redact_reference`,
  `public_error`, and `parameter_secrets`. Use typed failures raised by
  `Session` and keep provider-returned details as supplied. Applications can
  apply their own display or retention policy to provider details.
- Remove calls to `Session.register_secrets`, reads of `Session.secrets`, overrides
  of `Provider.known_secrets` and `Provider.config_secrets`, and model methods
  named `configured_secret_values`. Provider adapters still supply authentication
  through their request headers. The model's declarations control job write-back.
- Replace adapter reads and writes of `Provider.secrets` with request headers for
  authentication and model declarations for fields omitted from records.
- Drop the `secrets=` argument to `build_result_record`, `write_result_json`, and
  `embed_result_metadata`. Call `validation_error` with the exception alone.
- When using a custom registry, pass the selected model class as `model=` to
  `build_result_record`, `write_result_json`, and `embed_result_metadata`.
  The supplied model applies even when the record lacks `app_id`. Without
  `model=`, these helpers use `app_id` and the provider name, when available,
  to look up the model in the default registry.
- Float fields of every provider's models reject infinity and NaN. Job and
  matrix values that contain them fail validation with a field location before
  the job is accepted. Replace them with finite numbers.
- Topaz records omit `presigned_url` from external inputs and destinations.
  Embedded PNG and JPEG records also omit `role_arn` and `external_id`. Supply
  the values required by the model when preparing a new job from a record.
