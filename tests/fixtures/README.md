The synthetic JSON fixtures follow the raw REST JSON documented by Google, read on
2026-11-27. They are not responses captured from a live generation. The media bytes
are short sentinels so tests distinguish model output from echoed user input.

- https://aistudio.google.com/api-reference/interactions-api
- https://aistudio.google.com/docs/omni#rest-response-schema

The REST API returns `steps[].content`; SDK convenience properties such as
`output_video` are not part of these fixtures.

`topaz-bloom-2.json` and `topaz-proteus.json` are minimal Topaz jobs. Place an
`input.png` or `input.mp4` beside the corresponding JSON before running it. Video
metadata is read locally with the `media` extra. The jobs use `TOPAZ_API_KEY` and
the optional `TOPAZ_BASE_URL`; they contain no credentials or captured responses.

`topaz-models-d1ef1fe.json` records the parameter schemas and request mappings of
the nine other models in `topazx` at commit `d1ef1fe`. The common image and video
schemas are stored once; each model records its added or overridden properties.
The `app_id` field belongs to gevanni's job wrapper and is excluded from these
parameter schemas. Each model has one request with defaults and one with all its
optional model fields configured. The data was produced locally from topazx's
`model_json_schema()`, `to_form_fields()` and `to_create_request_payload()` methods,
using explicit video metadata and synthetic storage and webhook URLs. Capturing
or testing these contracts sends no API requests and needs no credentials.

The `fal/` JSON files are runnable example jobs for the three supported fal models.
They are validated without credentials or network access by the tests. The reference
image URL is the public sample from the Qwen editing API documentation, read on
2026-11-28. Replace it with a public image URL or a local image path to use your own
input. Running these jobs sends generation requests; validation sends none.

- https://fal.ai/models/alibaba/qwen-image-3/edit/api
- https://fal.ai/models/kling/v4/flash/reference-to-video/api

`higgs-muse-models.json` records the input schemas that Higgsfield published for
Muse Image 2.0 and Muse Video 2.0, read on 2026-12-25, with the URL and SHA-256 of
each page. Capturing and testing them sends no generation requests.
