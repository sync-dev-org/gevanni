The synthetic JSON fixtures follow the raw REST JSON documented by Google, read on
2026-11-27. They are not responses captured from a live generation. The media bytes
are short sentinels so tests distinguish model output from echoed user input.

- https://aistudio.google.com/api-reference/interactions-api
- https://aistudio.google.com/docs/omni#rest-response-schema

The REST API returns `steps[].content`; SDK convenience properties such as
`output_video` are not part of these fixtures.

`topaz-bloom-2.yaml` and `topaz-proteus.yaml` are minimal Topaz jobs. Place an
`input.png` or `input.mp4` beside the corresponding YAML before running it. Video
metadata is read locally with the `media` extra. The jobs use `TOPAZ_API_KEY` and
the optional `TOPAZ_BASE_URL`; they contain no credentials or captured responses.

The `fal/` YAML files are runnable example jobs for the three supported fal models.
They are validated without credentials or network access by the tests. The reference
image URL is the public sample from the Qwen editing API documentation, read on
2026-11-28. Replace it with a public image URL or a local image path to use your own
input. Running these jobs sends generation requests; validation sends none.

- https://fal.ai/models/alibaba/qwen-image-3/edit/api
- https://fal.ai/models/kling/v4/flash/reference-to-video/api
