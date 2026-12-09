# Write job JSON

Use a UTF-8 JSON object with `app_id` and a model-specific `parameters` object.
Start with [../examples/image.json](../examples/image.json) for a Gemini image:

```json
{
  "app_id": "gemini-nano-banana-2.1",
  "parameters": {"prompt": "A friendly robot in a sunlit workshop"}
}
```

Choose the app ID from `gev PROVIDER models`. Inspect its parameter schema in the
Playground Models screen or the REST schema endpoint described in
[workflow.md](workflow.md). Fields for images, audio, video, editing, and external
outputs vary by model; the example above is not a universal parameter schema.

Optional job fields are `iterations` (default 1), `max_concurrency` (default 8),
and `matrix_axes`. For example, two prompt choices repeated twice create four
tasks:

```json
{
  "app_id": "gemini-nano-banana-2.1",
  "parameters": {"prompt": "Day"},
  "iterations": 2,
  "max_concurrency": 4,
  "matrix_axes": {
    "mode": "cartesian",
    "axes": [{"field": "prompt", "values": ["Day", "Night"]}]
  }
}
```

Input paths resolve under the service root, including matrix inputs. A job file's
own directory does not set the input base. Use paths within the root or input
descriptors returned by the service's upload API. A descriptor has `digest`,
`filename`, and `mime_type`; retain the returned values rather than inventing a
digest. For fal models requiring CDN URLs, `gev fal upload image.png` uploads a
local file through the service and prints the local path and CDN URL as TSV.
Use that URL only in fields accepted by the selected model.

Do not add `output_dir`, `slug`, or output `version` to generation jobs. The
service stores artifacts; download or export them after generation. Validate with
`gev PROVIDER validate -c job.json` before submission. If the input or model
changes, validate again. Keep API keys out of JSON.
