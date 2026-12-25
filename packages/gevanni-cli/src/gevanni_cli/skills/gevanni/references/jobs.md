# Write job JSON

Use a UTF-8 JSON object with `app_id` and a model-specific `parameters` object.
Start with [../examples/image.json](../examples/image.json) for a Gemini image:

```json
{
  "app_id": "gemini-nano-banana-2.1",
  "parameters": {"prompt": "A friendly robot in a sunlit workshop"}
}
```

Choose the app ID from `gev PROVIDER models`. Use `gev PROVIDER schema MODEL`
to inspect its parameters. Fields for images, audio, video, editing, and external
outputs vary by model; the example above is not a universal parameter schema.

Optional job fields are `iterations` (default 1), `max_concurrency` (default 8),
and `matrix_axes`. Without `matrix_axes`, `iterations` repeats the same
generation as separate tasks. With `matrix_axes`, each cell of the axes becomes
one task and `iterations` is treated as 1. For example, two prompt choices
create two tasks:

```json
{
  "app_id": "gemini-nano-banana-2.1",
  "parameters": {"prompt": "Day"},
  "max_concurrency": 4,
  "matrix_axes": {
    "mode": "cartesian",
    "axes": [{"field": "prompt", "values": ["Day", "Night"]}]
  }
}
```

An axis can also set several fields together. Each entry in `value_set` lists
one value per field, in the order of `fields`. A `null` value keeps that field's
value from `parameters`. Also set a value in `parameters` for each field that an
axis changes. Validation rejects an axis that names a field missing from
`parameters`. This job creates two tasks:

```json
{
  "app_id": "gemini-nano-banana-2.1",
  "parameters": {"prompt": "Day", "aspect_ratio": "1:1"},
  "matrix_axes": {
    "mode": "cartesian",
    "axes": [
      {
        "fields": ["prompt", "aspect_ratio"],
        "value_set": [["Day", "16:9"], ["Night", null]]
      }
    ]
  }
}
```

`client_metadata` is an optional top-level JSON object. `gev` sends it with the
job, and the backend passes it to where results are stored. It is not sent to
the provider or written to generation records. Its meaning depends on the
backend, so add it only when the user or backend documentation says which keys
to use.

Write local paths in the model's file input fields, including matrix values.
The `validate` and `run` commands resolve relative paths from the directory containing
the job JSON and upload the files before sending the job. Absolute paths work
as written. You can also run `gev PROVIDER upload-input image.png` and paste the
returned `input` object into a job for the same backend. Keep its `cache_id`,
`digest`, `filename`, and `mime_type` together.

For a fal model that requires a CDN URL, `gev fal upload image.png` prints the
local path and CDN URL as TSV. Put the URL in a field that accepts it.

For Topaz, `gev topaz estimate -c job.json` estimates the job's cost before you
run it, and `gev topaz credits` shows the available credits. Neither command
creates a job. Unlike `validate` and `run`, `estimate` does not upload local
files. Run `gev topaz upload-input FILE` first and put the returned `input`
object in `source_path`.

Do not add `output_dir`, `slug`, or output `version` to generation jobs. The
service stores artifacts; download or export them after generation. Validate with
`gev PROVIDER validate -c job.json` before submission. If the input or model
changes, validate again. Keep API keys out of JSON.
