# gevanni

gevanni provides a Python library for calling image, video, and other generation APIs
from Python and JSON jobs and a REST and SSE service with an expiring artifact cache.
The separate `gevanni-cli` package provides the `gev` CLI, and gevanni-webui provides
the browser interface. Provider API subcommands include `gev gemini` for the Gemini
API, `gev vertex-ai` for Google Cloud Agent Platform (formerly Vertex AI),
`gev topaz` for Topaz Labs image and video processing APIs, `gev fal` for fal.ai,
and `gev litellm` for a LiteLLM proxy.

The two Google subcommands accept image, video, speech, and music jobs with a common
structure. `gev gemini` authenticates with an API key, while `gev vertex-ai` uses
Google ADC (Application Default Credentials). Speech uses Gemini TTS, and music uses
Lyria. `gev gemini` calls every model through the Interactions API and receives image,
TTS, and music responses without streaming.

| Model | `gev gemini` | `gev vertex-ai` |
|---|---|---|
| `gemini-nano-banana-2.1` (image) | Interactions API | `generateContent` (synchronous) |
| `gemini-nano-banana-3` (image) | Interactions API | `generateContent` (synchronous) |
| `gemini-omni-1.2-flash` (video) | Interactions API | Interactions API |
| `gemini-3-pro-image` (image) | Interactions API | `generateContent` (synchronous) |
| `gemini-3.1-flash-image` (image) | Interactions API | `generateContent` (synchronous) |
| `gemini-3.1-flash-lite-image` (image) | Interactions API | `generateContent` (synchronous) |
| `gemini-2.5-flash-image` (image) | Interactions API | `generateContent` (synchronous) |
| `gemini-3.8-flash-tts` (speech) | Interactions API | `generateContent` (synchronous) |
| `gemini-3.8-flash-lite-tts` (speech) | Interactions API | `generateContent` (synchronous) |
| `lyria-002` (music) | — | `predict` (synchronous) |
| `lyria-3-pro-preview` (music) | Interactions API | Interactions API (streaming; saved after completion) |
| `lyria-3-clip-preview` (music) | Interactions API | Interactions API (streaming; saved after completion) |
| `lyria-3.5` (music) | Interactions API | — |

Requires Python 3.12 or later.

## Installation

### Install from PyPI

To use `gev` with the standard REST and SSE service, install both packages in
your Python environment.

```bash
python -m pip install 'gevanni[server]' gevanni-cli
```

To make `gev` available outside that environment, install it as a uv tool, then
open a new terminal.

```bash
uv tool install gevanni-cli
uv tool update-shell
```

Follow [Use the CLI](#use-the-cli) to start the server and generate a file.

To import the generation library from Python, install `gevanni` in the
environment that runs your Python code. To use image helpers or read Topaz
video metadata on the server, install `gevanni[server,media]`.

### Install a wheel from GitHub Releases

Download `gevanni-X.Y.Z-py3-none-any.whl` for your chosen version from
[GitHub Releases](https://github.com/sync-dev-org/gevanni/releases). Replace `X.Y.Z`
with the downloaded version and run either command below in the directory containing
the file:

```bash
pip install './gevanni-X.Y.Z-py3-none-any.whl[server]'
```

```bash
uv tool install './gevanni-X.Y.Z-py3-none-any.whl[server]'
uv tool update-shell
```

To include the `media` extra, replace `[server]` with `[server,media]`.
Installing from a wheel still requires network access to download dependencies.

## Claude Code skill

`gevanni-cli` includes the `gevanni` skill for choosing models, writing job JSON,
submitting jobs, and retrieving generated files. On macOS and Linux, run this
command after installing or updating `gevanni-cli`:

```bash
gev skill install
```

The destination is `~/.claude/skills/gevanni/`, or
`<CLAUDE_CONFIG_DIR>/skills/gevanni/` when `CLAUDE_CONFIG_DIR` is set. Installation
needs neither a running gevanni service nor provider credentials. It replaces
previous installations marked with `.gevanni-skill`, keeping the skill aligned
with the installed `gev` version. If an existing `gevanni` directory has no marker,
the command preserves it and explains how to move it or select another Claude
Code configuration. Ask Claude Code to use gevanni for your generation request,
or invoke `/gevanni`.

To remove the skill:

```bash
gev skill uninstall
```

Removal only deletes a skill carrying the `.gevanni-skill` marker. Running the
command when no skill is installed succeeds.
Use `gev skill --help`, `gev skill install --help`, and
`gev skill uninstall --help` for examples and troubleshooting.

## Jobs, tasks, and artifacts

Each REST submission creates a job. The service expands its iterations or matrix
into numbered tasks with settled parameters, seeds, and labels. The provider may
return several artifacts from one task. Each artifact has its own position and URL.

The standard service keeps job and task state in memory. It streams output files
into a disk cache and marks a task complete when the cache accepts all its
artifacts. Cache URLs remain valid for 24 hours after the files finish writing,
including after a restart. The service reports storage failures separately from
provider failures. A full cache refuses new files and preserves unexpired files.

A job has `app_id`, `parameters`, and optional `iterations`, `max_concurrency`,
and `matrix_axes`. Use the client's export command to choose a destination
for local files.

## Use from Python

`gevanni.core` is the public entry point for calling providers. `gevanni.server`
handles job expansion, execution, and delivery to a result sink; `gevanni.helper` provides
optional file operations on files chosen by the caller. `gevanni.core` does not
depend on helper, server, or CLI, and helper does not depend on server or the database.
The package root, `gevanni`, exports no public names.

```python
from pathlib import Path

from gevanni.core import Job, Session


async def generate():
    job = Job.from_mapping(
        {
            "app_id": "gemini-nano-banana-2.1",
            "parameters": {"prompt": "A friendly robot in a sunlit workshop"},
        },
        base_dir=Path.cwd(),
    )
    async with Session("gemini") as session:
        validation = session.validate(job)  # No credentials or network access required
        result = await session.run(job)
        for artifact in result.artifacts:
            async with artifact.open() as chunks:
                data = b"".join([chunk async for chunk in chunks])
            print(artifact.mime_type, len(data))
        return validation, result
```

`gevanni.core.Job` holds the `app_id` and `parameters` for one generation.
`Job.from_json(Path("job.json"))` and `Job.from_mapping(..., base_dir=...)` perform
the same validation. Relative input paths are resolved against the JSON file's
directory or the explicitly supplied directory, respectively.
Open and close `Session` with `async with`; multiple tasks in the same event loop
can share it. Credentials and the HTTP client are initialized on the first request,
and the client is closed when the session ends.

`await session.run(job)` polls until completion, while
`await session.fetch(result.reference)` retrieves the status once.
`fetch(..., wait=True)` waits for completion.
`await session.cancel(result.reference)` cancels using the recorded reference.
Providers whose routing can be determined from an ID alone also accept an ID string
instead of a reference. `Result` contains `status`, a nullable `request_id`, a
reference, metadata, an external output receipt, and artifacts in generation order.
Each artifact provides a readable stream, a MIME type, and an extension hint.
Core does not assign service job IDs, task numbers, or artifact positions.

Lyrics and captions are included alongside audio as `text/plain` artifacts.
If a provider returns only a value with no file or external output, the value in the
completed response becomes an `application/json` artifact. A completed response with
no file, value, or external output is reported as a failure.

Pass explicit credentials and endpoints through configuration such as
`Session(..., config=GeminiConfig(...))`. Import configuration types from
`gevanni.core`. Explicit fields take precedence over environment variables;
unspecified fields fall back to the environment. When Google credentials are not
supplied, the standard ADC discovery process is used.

Local inputs accept paths or descriptors with a digest, original filename, and
MIME type. A Python caller can pass an `input_resolver` to `Session` to lend a
readable `gevanni.core.InputFile` for each descriptor. Keep the path readable
for the duration of the operation. Generation records retain the permanent
input identifiers.

Inspect validation failures through `JobValidationError.issues`, HTTP failures
through `APIError.status_code` and the provider's `code` and `message`, and transport
failures through `TransportError.kind`. Failures after acceptance carry
`AcceptedInteractionError.request_id`, `status`, `result`, and `cause`.
Catch all library exceptions with `GevanniError`. Provider failures and cancellations
are returned in `Result.status` rather than raised as exceptions.
gevanni uses configured API keys and access tokens for authentication. It leaves
them out of the output it constructs and preserves provider-returned codes,
messages, and metadata.

The optional `on_event` argument to `Session.run` is a synchronous or asynchronous
callable that receives a `GenerationEvent`. `accepted` reports when the acceptance
ID becomes known; `submitted` reports when the creation request, including uploads,
has finished sending; `finished` reports when the result or exception is final.
Callers can associate events with their own generation records through a closure.
Each notification includes a copy of the job with the model's omitted fields removed.

Applications writing their own job records can use the selected model's
`parameters_for_writeback` method. It creates an independent JSON copy of
partial or validated parameters and omits the fields declared for the destination.
Use `target="record"` for job and JSON records and `target="image"` for embedded
metadata. To inspect the locations of omitted fields in a JSON mapping, use
`excluded_parameter_paths` with the same target.
Call the record helpers with the job or record and call `validation_error` with
the exception alone. Use the typed exceptions from `Session` for provider failures.

```python
from gevanni.core import default_registry

provider = next(provider for provider in default_registry().all() if provider.name == "topaz")
model = provider.model_for("topaz/proteus/express")
parameters = {
    "source_external": {"presigned_url": "https://example.invalid/clip?signature=example"}
}

written = model.parameters_for_writeback(parameters, target="record")
```

Python applications can construct a `gevanni.server.JobService` with a result
sink and an optional provider configuration source. Use `validate_job`,
`submit`, and `get_job` to validate, run, and inspect a whole job. Await
`stop_submissions(job_id)` to stop unsent tasks as `not_submitted` and receive
the current job snapshot without waiting for tasks to finish. Generations
that have already started continue through delivery. Use `cancel_job(job_id)`
to also request provider cancellation for accepted generations still in progress.
The result sink reads each artifact stream and returns a `ResultAcknowledgement`
after receiving the complete result.

## Optional helpers

The service embeds JSON in image bytes before placing them in the cache.
Client applications create thumbnails, contact sheets, comparison images, and result
JSON files when needed. Pass a source path for reading and a separate destination
to the public operations in `gevanni.helper`.

| Operation | Input and output |
|---|---|
| `write_contact_sheet(paths, path=..., mime_types=...)` | A JPEG arranging two or more still images at half their dimensions |
| `write_thumbnail(source, path=..., mime_type=...)` | A JPEG with a maximum long edge of 1024px |
| `write_comparison(source, output, path=..., source_mime=..., output_mime=...)` | A JPEG with centered square crops of the input and output side by side |
| `build_result_record(job, result, provider=...)` | A record of one generation |
| `write_result_json(record, path=...)` | A JSON file containing the supplied generation record |
| `embed_result_metadata(data, record)` | PNG/JPEG bytes with the record embedded |

```python
from pathlib import Path

from gevanni.helper import write_thumbnail

report = write_thumbnail(Path("artifact.png"), path=Path("preview.jpg"))
```

For a custom registry or a record without `app_id`, pass the selected model class
as `model=` to `build_result_record`, `write_result_json`, and `embed_result_metadata`.
The helpers use the default registry only when you omit `model=`.

Treat source paths as read-only and choose a separate path
for helper output. Helpers that create files return `HelperReport.paths` and
`warnings` without changing the original generation status.
Image helpers use OpenCV from the `media` extra, and embedding uses Pillow.
They return warnings when the extra is missing or an image cannot be processed.

Embedded metadata uses `schema: "gevanni.result"` and `schema_version: 4`.
The record contains the job used for the task that created the image,
the seed, submission and completion times, input sha256 digests and descriptors,
the provider reference and metadata, and `generator`.
`generator` contains `name: "gevanni"`, the package `version`, `provider`, and `model`.
ASCII JSON is stored in PNG iTXt under the keyword `gevanni`, or in JPEG Exif
`UserComment`. Embedding preserves compressed image data. The record uses permanent
input identifiers and omits fields declared by the model. Topaz omits `presigned_url`
from all written job records and omits `role_arn` and `external_id` from image
metadata. Supply any omitted values needed for a new generation before resubmitting
the job. If size or format prevents embedding, the original
bytes and a warning are returned. The service caches the bytes after embedding.

| Record format | `schema_version` | Main structure |
|---|---|---|
| v0.14.0 embedded metadata | `1` | `input_files` with path inputs |
| v0.15.0 embedded metadata | `1` | `input_files` with path and store inputs |
| Old storage format from v0.16.0 onward | `2` | `input_files` with path and store inputs |
| Job / task / artifact records | `3` | One task's record, without output destination settings |
| Current embedded metadata | `4` | One task's record with permanent input identifiers |

## Use the REST API

Install the `server` extra and start the service in one process.

```bash
gevanni serve --root ./workspace
```

The default root is `~/.gevanni`, the default host is `127.0.0.1`, and the
default port is `8716`. Use `--cache-dir` to change the cache directory from
`<root>/cache`. Use `--cache-max-bytes` to change the 10 GiB capacity limit.
`--max-concurrency` defaults to 8. A task holds a slot through provider work,
image embedding, and delivery to the cache. Recovery shares the same limit.

Set provider credentials in the environment of the process that starts the
service. For example, use `export GEMINI_API_KEY='<your-api-key>'` in a shell
or `$env:GEMINI_API_KEY = '<your-api-key>'` in PowerShell before starting
`gevanni serve`. Listing models, retrieving schemas, and validating jobs work
before provider credentials are set.

| Operation | HTTP | Response |
|---|---|---|
| List providers | `GET /api/providers` | Provider names and credential availability |
| List models | `GET /api/providers/{provider}/models` | Model IDs |
| Read a parameter schema | `GET /api/providers/{provider}/schema?model=<app_id>` | JSON Schema |
| Validate a job | `POST /api/providers/{provider}/jobs/validate` | Validation status and model ID |
| Submit a job | `POST /api/providers/{provider}/jobs` | HTTP 202 with `id` and `status_url` |
| Read a job | `GET /api/jobs/{id}` | The current job and ordered task snapshots |
| Watch a job | `GET /api/jobs/{id}/events` | SSE snapshots with the same JSON as job lookup |
| Cancel a job | `POST /api/jobs/{id}/cancel` | The current job and per-task cancellation results |
| Recover accepted work | `POST /api/providers/{provider}/recover` | Provider result and ordered artifact URLs |
| Cancel by provider reference | `POST /api/providers/{provider}/cancel` | Provider result |
| Delete a job record | `DELETE /api/jobs/{id}` | `{"deleted": false}` on the standard service |
| Download an artifact | `GET /api/artifacts/{id}` | Cached bytes and MIME type |
| Download by task and artifact number | `GET /api/jobs/{id}/tasks/{task}/artifacts/{number}` | The same artifact while the job is available |
| Upload an input | `POST /api/uploads` | HTTP 201 with `input` and `size_bytes` |
| Upload to fal | `POST /api/providers/fal/uploads` | HTTP 201 with `url` |
| Estimate Topaz costs | `POST /api/providers/topaz/jobs/estimate` | Provider JSON |
| Read Topaz credits | `GET /api/providers/topaz/credits` | Provider JSON |

### Supply files to the standard service

Upload each file to the service that will validate or run the job. Put the
entire `input` object from the response in the corresponding parameter. This
also applies to Topaz estimates and to each replacement in `matrix_axes`.
Even on localhost, the standard service returns HTTP 422 for a local file
path, including a path under `--root` or a base value replaced in every
matrix cell. Models that accept URLs continue to accept them.

This example uses `jq` to put the uploaded image in `parameters.images`
and sends the resulting job for validation.

```bash
server=http://127.0.0.1:8716
curl -fsS "$server/api/uploads" -F 'file=@reference.png' |
  jq '{app_id:"gemini-nano-banana-2.1", parameters:{prompt:"A bird", images:[.input]}}' > job.json
curl -fsS "$server/api/providers/gemini/jobs/validate" \
  -H 'Content-Type: application/json' --data-binary @job.json
```

The returned `input` contains a temporary `cache_id` and the permanent
`digest`, `filename`, and `mime_type`. The service validates all tasks before
submission and keeps their uploaded bytes available while they wait or run.
For new jobs the ID expires 24 hours after upload. Job snapshots and generation
records keep only the permanent identity. To reuse an exported job, upload
the original files again and replace each recorded input with the returned
`input` object.

### Track and recover jobs

The acceptance ID identifies the job in the current server process. A job
snapshot contains the status, ordered tasks, attempt events, provider
references, failures, and artifact URLs. After an SSE connection drops, read
the current state with `GET /api/jobs/{id}` before reconnecting. The stream has
no event IDs or replay. A job or artifact that is unavailable returns HTTP 404.

After restart, retrieve existing cache URLs directly until they expire. For
an accepted generation with a typed provider reference, request recovery.
Recovery checks provider status and retrieves completed results into the cache.

```bash
curl http://127.0.0.1:8716/api/providers/fal/recover \
  -H 'Content-Type: application/json' \
  -d '{"reference":{"request_id":"REQUEST_ID","model":"alibaba/qwen-image-3/edit"}}'
```

To cancel by provider reference, send the same `reference` object to the
provider's `/cancel` endpoint. For job cancellation, the service prevents
queued tasks from sending, asks the provider to cancel accepted work when
supported, and keeps completed artifacts available for their cache lifetime.

Open `/docs` for the OpenAPI descriptions. To embed the routes in Python, use
`gevanni.server.create_app(job_service=..., operations=..., authenticate=...,
authorize=...)`. To construct the standard configuration in Python, use
`gevanni.server.create_standard_app(Path("workspace"))`.

## Export artifacts to a directory

`gev <provider> export` saves the artifacts and `job.json` on the machine
running the CLI.

```bash
gev gemini export --job-id JOB_ID --out ./generated
```

Files go under `generated/JOB_ID/`, using the ID returned by the backend.
Artifact names follow `<task number>-<artifact number>.<extension>`. The
`job.json` file records the generated files and their SHA-256 checksums.
The command preserves existing files. When `--out` is omitted, export uses
the current working directory.

To save a single artifact, read its task and artifact numbers from the job
and use `gev <provider> download --help` to see the available options.

## Access from another machine on your tailnet

You can access the standard server's REST API, inputs, and generated files from
another machine on your tailnet. By default, gevanni listens on `127.0.0.1`.
Tailscale Serve on the same host provides an HTTPS entry point for the service.
For localhost access, use the startup and operation instructions above.

Use grants in your tailnet policy to restrict access to authorized devices and
TCP 443 on the serving host. The following example permits one device.
Replace the three example IPs in `hosts` with the Tailscale IPs of the authorized
device, the gevanni host, and an unauthorized test device, then merge these settings
and tests into your existing policy.

```json
{
  "hosts": {
    "client-device": "100.100.100.10",
    "gevanni-host": "100.100.100.20",
    "other-device": "100.100.100.30"
  },
  "grants": [
    {
      "src": ["client-device"],
      "dst": ["gevanni-host"],
      "ip": ["tcp:443"]
    }
  ],
  "tests": [
    {"src": "client-device", "proto": "tcp", "accept": ["gevanni-host:443"]},
    {"src": "other-device", "proto": "tcp", "deny": ["gevanni-host:443"]}
  ]
}
```

Grants and existing ACLs are additive: adding this narrow grant does not revoke
broader access allowed by another rule. Test authorized access and unauthorized
denial against the entire policy, including any allow-all rules. `deny` in `tests`
asserts that access is denied; it is not a rule that blocks connections.
Verify that authorized devices can reach the API and files through the HTTPS
entry point and that unauthorized devices are denied access.
See [how grants work](https://tailscale.com/docs/features/access-control/grants/grants-explained),
[grant syntax](https://tailscale.com/docs/reference/syntax/grants), and
[policy tests](https://tailscale.com/docs/reference/syntax/policy-file#tests).

Run the following on the host running `gevanni serve --root ./workspace`.
If Tailscale prompts you to enable HTTPS, follow its instructions.

```bash
tailscale serve --bg --https=443 http://127.0.0.1:8716
tailscale serve status
```

On an authorized device, open `/docs` at the HTTPS URL shown by `serve status`.
If you change the `gevanni serve` port, update Serve's forwarding destination as well.
Serve with `--bg` resumes sharing after a host restart, but the gevanni process must
be started separately.
See [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve) for command details.

For methods other than GET, HEAD, and OPTIONS, the service rejects requests with
HTTP 403 before processing if the `Origin` header differs from the destination origin
(scheme, host, and port). It also rejects `Origin: null`, while accepting requests
with no `Origin` and requests from the same origin.
The destination origin uses the scheme after uvicorn processes trusted proxy headers
and the `Host` header; the service does not read `X-Forwarded-Host` independently.
The same rules apply on localhost and the tailnet.

Requests without `Origin` are accepted so local CLI commands and scripts can use
the same workflow. This is less strict than the
[OWASP recommendation](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html#using-standard-headers-to-verify-origin)
to avoid accepting requests without both `Origin` and `Referer` unless an alternative
protection is in place. In tests with browser forms, fetch, no-referrer, and sandboxed
iframes, the browser sent the actual origin or `null`. Older browsers, extensions,
and intermediaries that remove headers have not been verified. The service does not
reject a request whose `Origin` header has been stripped.

## Use the CLI

Install `gevanni[server]` and `gevanni-cli` from PyPI as shown above. For this
example, set `GEMINI_API_KEY` in the server's environment before starting it.
Model discovery and validation work without the key.

```bash
gevanni serve --root ./workspace
```

In a second terminal with the same Python environment active, point `gev` at
the server and find a model.

```bash
export GEVANNI_SERVER_URL=http://127.0.0.1:8716
gev providers
gev gemini models
```

Pass `--server URL` to override `GEVANNI_SERVER_URL` for one command. Commands
that need a connection show configuration instructions when both settings are
missing. Use `gev gemini schema MODEL` to check a model's input fields.

Save this image job as `job.json`.

```json
{
  "app_id": "gemini-nano-banana-2.1",
  "parameters": {"prompt": "A friendly robot in a sunlit workshop"}
}
```

```bash
gev gemini validate -c job.json
gev gemini run -c job.json --out ./generated
```

`run` prints the accepted job ID, waits for processing, and saves the generated
files and `job.json` under `./generated/JOB_ID/`. Use `gev --help` or
`gev <provider> --help` for available operations.

### Job history and recovery

Job IDs from the standard server expire when the server process stops. Each
artifact URL remains valid for 24 hours after the server finishes writing the
file. Durable job history and the browser interface require a gevanni-webui
backend. In a setup with that backend, point `gev` at its API URL.

After a standard server restart, use `retry` with a saved `job.json` that contains
the provider reference, or pass the provider reference directly. Recovery works
while the provider can still return the result.

`delete --job-id` removes one job's history record on a server that keeps it.
The standard server reports that there is no history record to delete. Deleting
a record leaves the original artifacts in place. If the backend refuses deletion
while the job is running, cancel the job or wait for it to finish, then retry the
deletion.

```bash
gev gemini fetch --job-id JOB_ID
gev gemini retry --job-record ./generated/JOB_ID/job.json
gev gemini cancel --job-id JOB_ID
gev gemini export --job-id JOB_ID --out ./exported
gev gemini delete --job-id JOB_ID
```

`--iterations` and `--max-concurrency` override the values in the job JSON.
Ctrl-C ends the wait. Use the returned job ID with `fetch` to check the job or
with `cancel` to request cancellation. Use `retry` to recover output the
provider already accepted. It accepts a saved `--job-record`, a live
`--job-id`, or a typed JSON `--reference`. Use `gev PROVIDER retry --help`
for examples and output locations.

### Jobs with file inputs

Put a local file path in the model's input field. `gev validate` and `gev run`
upload the file to the configured backend before sending the job. Relative
paths start in the job JSON's directory, including in matrix values. To upload
explicitly, run `gev gemini upload-input ./reference.png` and put the returned
`input` object in the `images` array of a job for the same backend.

```json
{
  "app_id": "gemini-nano-banana-2.1",
  "parameters": {
    "prompt": "A friendly robot in a sunlit workshop",
    "images": ["reference.png"],
    "aspect_ratio": "16:9",
    "image_size": "2K"
  }
}
```

Example video job:

```json
{
  "app_id": "gemini-omni-1.2-flash",
  "parameters": {
    "prompt": "A slow camera move through a sunlit workshop",
    "aspect_ratio": "16:9",
    "resolution": "720p",
    "duration": "6s"
  }
}
```

`images` and `videos` are arrays of local paths or uploaded input objects. The service sends
their content as inline data. For the Interactions API, `seed` is passed as
`generation_config.seed` when supplied. Image models in `gev vertex-ai` do not support
`seed`; supplying it causes a validation error before any API call.
Image generation in `gev gemini` continues to accept `seed`.
Video requests use `background: true` and `store: true`.

Image options for both subcommands:

| Model | `aspect_ratio` | `image_size` | Video input (`videos`) |
|---|---|---|---|
| `gemini-nano-banana-2.1` | 14 ratios | `1K`, `2K`, `4K` | Yes |
| `gemini-nano-banana-3` | 14 ratios | `1K`, `2K`, `4K`, `8K` | Yes |
| `gemini-3-pro-image` | 14 ratios | `1K`, `2K`, `4K` | No |
| `gemini-3.1-flash-image` | 14 ratios | `"512"`, `1K`, `2K`, `4K` | Yes |
| `gemini-3.1-flash-lite-image` | 14 ratios | `1K` | Yes |
| `gemini-2.5-flash-image` | 10 ratios | Not available | No |

The 10 aspect ratios are `1:1`, `2:3`, `3:2`, `3:4`, `4:3`, `4:5`, `5:4`, `9:16`,
`16:9`, and `21:9`. Models with 14 ratios additionally accept `1:4`, `4:1`, `1:8`,
and `8:1`. `aspect_ratio` and `image_size` are optional.
Specify `"image_size": "512"` as a string.
Gemini API image requests use `response_format` with `type: image`, `aspect_ratio`,
and `image_size`. Agent Platform uses `responseModalities: ["IMAGE"]` and `imageConfig`.
Supplementary text returned with images is not saved.

For example, run the following job with `gev gemini run -c image.json` to generate
an image with `gemini-3.1-flash-image`, which also accepts video references:

```json
{
  "app_id": "gemini-3.1-flash-image",
  "parameters": {
    "prompt": "A friendly robot in a sunlit workshop",
    "aspect_ratio": "16:9",
    "image_size": "512",
    "seed": 42
  }
}
```

`seed` is optional for image generation in `gev gemini`. To use another image model,
adjust `app_id` and `parameters` according to the table above.
Omit `seed` for `gev vertex-ai`. `gev gemini` passes image seeds in the request,
but their effect on each model has not been measured.

Example single-speaker TTS job for either subcommand:

```json
{
  "app_id": "gemini-3.8-flash-tts",
  "parameters": {
    "prompt": "Hello. The weather is lovely today.",
    "voice": "Kore",
    "style": "cheerful and friendly"
  }
}
```

The single-speaker `voice` and `style` fields are optional.

Example conversation with two speakers:

```json
{
  "app_id": "gemini-3.8-flash-tts",
  "parameters": {
    "speakers": [
      {
        "name": "Joe",
        "voice": "Puck"
      },
      {
        "name": "Jane",
        "voice": "Kore"
      }
    ],
    "turns": [
      {
        "speaker": "Joe",
        "text": "How was your weekend?"
      },
      {
        "speaker": "Jane",
        "text": "It was great, thanks.",
        "style": "excited"
      }
    ]
  }
}
```

Per-turn `style` is optional. In either example, you can replace `app_id` with
`gemini-3.8-flash-lite-tts`.
Specify either `prompt` or the pair (`speakers`, `turns`).
`speakers` must contain exactly two uniquely named speakers, each with a `voice`.
List turns in order, with each `speaker` matching a name in `speakers`.
Single-speaker and per-turn `style` are passed through `speech_metadata` in each
text's `annotations` for the Gemini API, or `speechMetadata` for Agent Platform;
they are not appended to the spoken text.
The Gemini API specifies voices in `generation_config.speech_config` and the output
type as `response_format: {type: audio}`.
TTS saves the API's WAV response, including its header, without conversion.
Field mappings and audio format follow
[Google's TTS documentation](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/text-to-speech/overview).

Example Lyria 2 music job for `gev vertex-ai`:

```json
{
  "app_id": "lyria-002",
  "parameters": {
    "prompt": "A calm acoustic folk song with a gentle guitar melody and soft strings.",
    "negative_prompt": "drums, electric guitar",
    "sample_count": 2
  }
}
```

`negative_prompt` and `sample_count` are optional; `sample_count` accepts 1 through 4.
Write `prompt` in US English. `seed` is also optional, but cannot be combined with
`sample_count`. For example, replace `sample_count: 2` above with `seed: 98765` to
generate with a seed. gevanni does not add `sample_count` automatically when a seed
is supplied. In `predict`, `prompt`, `negative_prompt`, and `seed` go in `instances`,
while `sample_count` goes in `parameters`.
Lyria 2 saves every WAV returned in `predictions` without conversion.
Field mappings follow
[Google's Lyria API reference](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/models/lyria-music-generation);
the output count limit and prompt language follow the
[Lyria 2 model documentation](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/lyria/lyria-002).

Example Lyria 3 music job for either subcommand:

```json
{
  "app_id": "lyria-3-pro-preview",
  "parameters": {
    "prompt": "A warm acoustic folk song at 100 BPM, about 60 seconds long, with gentle vocals."
  }
}
```

For reference images, add an `images` array of local paths or uploaded input objects to
`parameters` as in the image job above. Set `app_id` to
`lyria-3-clip-preview` to use the model for shorter clips.
`gev gemini` also accepts `app_id: lyria-3.5`, with up to 10 images.
This image count limit does not apply to the other two Lyria models.
`prompt` is required; describe BPM and duration in the prompt text.
The service sends the uploaded images as inline data.
The image input format follows
[Google's Lyria 3 generation examples](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/music/generate-music).
Both `gev vertex-ai` models use `GOOGLE_CLOUD_LOCATION=global`.
`gev vertex-ai` calls the Interactions API with `stream: true` and `store: false`,
consuming the SSE response to completion. `gev gemini` uses no streaming for Lyria
and sends the prompt and optional images in `input`.
Both return MP3 audio and UTF-8 lyrics and captions as artifacts.
Each text content becomes one artifact; lyrics and captions arriving in the same
content are not split or modified. Music responses without audio are errors.
For `gev vertex-ai`, a stream ending before `interaction.complete` is also an error.

`run` submits the job and waits for its results. `fetch` reads the job and task
states recorded by the backend. `retry` checks accepted provider generations
and saves completed results. `fetch` and `cancel` use the job ID returned by
the backend.
`validate` checks job and model values through the service API without provider API
calls or credentials. The service stores model outputs as artifacts. Client
applications can optionally create helper images or result JSON files.
Stdout returns indented JSON containing tasks and artifacts.

For images, TTS, Lyria 2, and Lyria 3 in `gev vertex-ai`, provider results have no
interaction ID for retrieval or cancellation, so `request_id` is `null`.
The service always assigns an acceptance `id`, including for synchronous APIs.
`fetch` returns already completed and stored artifact records without submitting
another generation. `cancel` also preserves completed results.
Retrieval and cancellation of accepted, incomplete generations use the provider
references recorded by the service.
When calling providers directly from Python, pass `Result.reference` to
`gevanni.core.Session.fetch` or `cancel`. References for synchronous APIs raise an
exception indicating that the operation is unavailable.

Example CLI result (some task details omitted):

```json
{
  "id": "service-job-id",
  "status": "completed",
  "tasks": [
    {
      "number": 1,
      "status": "completed",
      "provider_result": {"request_id": "image-001", "status": "completed"},
      "artifacts": [
        {
          "number": 1,
          "mime_type": "image/png",
          "extension_hint": ".png",
          "url": "/api/artifacts/cache-id"
        }
      ]
    }
  ]
}
```

The CLI leaves the input job file unchanged. Save the acceptance ID for
`fetch --job-id` and `cancel --job-id` while the server process is running.
Keep provider references and cache URLs for recovery after a restart.
Even when generation or storage fails after acceptance, the result JSON includes
`id`, any known provider `request_id`, task statuses, and committed artifacts.
Check the exit code as well: the provider may report `completed` despite a storage
failure. The CLI does not automatically resubmit a job after a transport failure.
Validation, transport, and storage failures return exit code 1; generation statuses
such as `failed` and `cancelled` return exit code 2.
`cancel` preserves completed results and also exits successfully for successfully
cancelled or unsubmitted generations.

Provider endpoint and authentication settings passed to the service process:

| Subcommand | Authentication | Endpoint override variable | Default endpoint |
|---|---|---|---|
| `gev gemini` | Environment variable `GEMINI_API_KEY` | `GOOGLE_GEMINI_BASE_URL` | `https://generativelanguage.googleapis.com` |
| `gev vertex-ai` | Google ADC | `GOOGLE_VERTEX_BASE_URL` | `https://aiplatform.googleapis.com` |
| `gev topaz` | Environment variable `TOPAZ_API_KEY` | `TOPAZ_BASE_URL` | `https://api.topazlabs.com` |
| `gev fal` | Environment variable `FAL_KEY` | `FAL_QUEUE_RUN_HOST` | `https://queue.fal.run` |
| `gev litellm` | Environment variable `LITELLM_API_KEY` | `LITELLM_BASE_URL` | None (required) |

`gev vertex-ai` requires `GOOGLE_CLOUD_PROJECT` and defaults
`GOOGLE_CLOUD_LOCATION` to `global`. For another location, also set
`GOOGLE_VERTEX_BASE_URL` to that location's endpoint. gevanni does not construct an
endpoint hostname from the location.

Prepare ADC on a host with the Google Cloud CLI installed:

```bash
gcloud auth application-default login --no-launch-browser
gcloud auth application-default set-quota-project <project-id>
export GOOGLE_CLOUD_PROJECT=<project-id>
gevanni serve --root ./workspace
```

Your account needs permission to use the Agent Platform API in the target project.
Credentials remain in files managed by gcloud; gevanni reads ADC through `google-auth`.
It refreshes access tokens before requests as needed, including during long generation
waits. gevanni does not write credentials to files or a keychain.
Set the Gemini generation API key in `GEMINI_API_KEY` in the environment of the process
that starts `gevanni serve`. The service uses provider credentials for authentication
and preserves the response details supplied by providers.
`validate`, fal `upload`, and Topaz `estimate` and `credits` are also REST clients of
the service. Pass fal and Topaz credentials to the `gevanni serve` process as well.

## Process images and videos with Topaz

`gev topaz` supports the following models:

| Input | app_id |
|---|---|
| Image | `topaz/bloom-2`, `topaz/bloom-creative`, `topaz/bloom-realism` |
| Video | `topaz/proteus`, `topaz/astra-2` |
| Video (Starlight) | `topaz/starlight-precise-2.5`, `topaz/starlight-precise-2.6`, `topaz/starlight-fast-2`, `topaz/starlight-hq`, `topaz/starlight-mini`, `topaz/starlight-sharp` |
| Video (express) | `topaz/proteus/express`, `topaz/astra-2/express` |
| Video (Starlight express) | `topaz/starlight-precise-2.5/express`, `topaz/starlight-precise-2.6/express`, `topaz/starlight-fast-2/express`, `topaz/starlight-hq/express`, `topaz/starlight-mini/express`, `topaz/starlight-sharp/express` |

For image jobs, specify exactly one of `source_path`, `source_url`, or `source_id`.
For a local file, put its path in `source_path`.
The default `seed` is 2 for Bloom 2 and 1 for Bloom Creative and Bloom Realism.

```bash
jq -n '{app_id:"topaz/bloom-2", parameters:{source_path:"input.png", output_format:"png"}}' > job.json
```

For regular video models, the service submits to `video/` and then transfers
the cached video to Topaz. Supply the video and output dimensions together.

```bash
jq -n '{app_id:"topaz/proteus", parameters:{
  source_path:"input.mp4", output_width:1280, output_height:720
}}' > job.json
```

The service preserves explicit input dimensions, frame rate, frame count, duration,
file size, and container. It fills in missing values from the uploaded video
and its original filename. Reading video metadata
and estimating image costs require the `media` extra.
Without that extra, importing the library, retrieving model schemas, and validating
jobs with all video metadata supplied still work.
Install the `media` extra in the service environment for generation as well, using
`pip install 'gevanni[server,media]'` or
`uv tool install --reinstall 'gevanni[server,media]'`, then start
`gevanni serve --root ./workspace`.

```bash
gev topaz validate -c job.json
gev topaz estimate -c job-with-uploaded-input.json
gev topaz credits
gev topaz run -c job.json
gev topaz fetch --job-id <service-job-id>
gev topaz cancel --job-id <service-job-id>
```

`gev topaz estimate` accepts an uploaded `source_path` object. For
`job-with-uploaded-input.json`, put the `input` object returned by
`gev topaz upload-input FILE` in `source_path`.
The service needs the `media` extra to read image dimensions for estimates.
Non-express video estimates use Topaz `POST video/` and return response fields such
as `requestId` and `estimates` unchanged.

`TOPAZ_BASE_URL` overrides image, video, and account endpoints together.
In Python, import `TopazConfig` from `gevanni.core` and pass explicit values through
`Session("topaz", config=TopazConfig(api_key=..., base_url=...))`.
Explicit fields take precedence over environment variables; only `None` fields fall
back to the environment. Images are polled every 2 seconds for up to 1800 seconds;
videos every 15 seconds for up to 64800 seconds.
Explicit `poll_interval` and `poll_timeout` values on the Python `Session` override
model defaults. For retrieval and cancellation from Python, pass the
`Result.reference` returned by generation. It contains the request ID and model,
so image and video retrieval can use the appropriate route.

The video `destination_external` field specifies an S3 output destination.
For example, add the following to `parameters`:

```json
{
  "destination_external": {
    "presigned_url": "https://storage.example.invalid/output.mp4?signature=EXAMPLE"
  }
}
```

To use an S3 role, replace `presigned_url` with `bucket_name`, `key`, and
`aws_credentials: {role_arn: ..., external_id: ...}`.
When external delivery completes, gevanni returns `Result.receipt` without downloading
the output; the receipt excludes signatures and credentials.
The service returns the external output receipt with the completed task.
Artifacts containing only receipts are excluded from exported files.
To fetch an external output later, pass its `Result.reference`, which retains the
external destination, to `Session.fetch`.
The standard server's typed recovery route uses the saved provider reference.
The service can save the receipt without OpenCV even after the original input
video has been deleted. Image API `credits` consumption is retained in
`Result.metadata` for generation and recovery.
Each video model also has an express ID ending in `/express`, such as
`topaz/proteus/express`, which always submits to `video/express`. Both kinds of model
reject the `express` parameter. Express models accept an uploaded `source_path` without
decoding its metadata, or an S3 input in `source_external` with an explicit
`source_container`. Only express models accept `source_external`;
`destination_external` is available for both kinds of model. Check express costs in
the API's `estimates` returned after submission.

## Use a LiteLLM proxy

`gev litellm` calls the following models through a LiteLLM proxy. Omni and GPT Image
use the same parameter fields, defaults, and value ranges as `gev gemini` and
`gev openai`, respectively. Nano Banana generation accepts `prompt`, `n`
(1–10, default 1), and optional `aspect_ratio` and `image_size` fields. The two optional
fields accept the same values as the corresponding `gev gemini` model.
`image_size` accepts `1K`, `2K`, `4K`, or `8K` for Nano Banana 3, `1K`, `2K`, or `4K` for Nano Banana and Pro Image, and only
`1K` for Flash Lite Image. Its `/edit` models also require `image`, containing 1–16
uploaded PNG, JPEG, or WebP files. Supplied dimensions are sent as JSON fields for
generation and multipart fields for editing; omitted dimensions are left out.

| Model | API used | Subcommand with the same definition |
|---|---|---|
| `gemini-nano-banana-2.1` (image) | Images API generation | — |
| `gemini-nano-banana-3` (image) | Images API generation | — |
| `gemini-3-pro-image` (image) | Images API generation | — |
| `gemini-3.1-flash-lite-image` (image) | Images API generation | — |
| `gemini-omni-1.2-flash` (video) | Interactions API | `gev gemini` |
| `gpt-image-2.5-sunburst` (image) | Images API | `gev openai` |
| `gpt-image-2.5-flare` (image) | Images API | `gev openai` |
| `gpt-image-2` (image) | Images API | `gev openai` |

Each image model also has an editing model with `/edit` appended to its ID, such as
`gemini-nano-banana-2.1/edit` or `gpt-image-2/edit`. Generation models accept no source
image fields and always use `images/generations`. Editing models require source
images and always use `images/edits`. For GPT Image editing, use `image` for local
paths or uploaded inputs, or `images` for URL references. Supply one of those fields.
The same split applies to every GPT Image model in `gev openai`, including snapshots.
The model name sent to the provider excludes the `/edit` suffix.

`gev litellm` has no default endpoint. Pass the proxy-issued API key in
`LITELLM_API_KEY` and the proxy endpoint in `LITELLM_BASE_URL` to the service process.
The REST provider list reports `litellm` credentials as configured only when both
values are nonempty.
Interactions API models use `<LITELLM_BASE_URL>/v1beta/interactions` with the API key
in the `x-goog-api-key` header. The creation response's `x-litellm-model-id` is retained
in the reference's status and cancellation URLs. Retrieval and cancellation send
that deployment ID in both the `model` query parameter and `x-litellm-model` header,
including after a service restart. If no deployment ID was retained, they send the
generation's model name instead.
Images API models use `<LITELLM_BASE_URL>/v1/images/generations` and
`<LITELLM_BASE_URL>/v1/images/edits`, with `Authorization: Bearer` authentication.

```bash
uv run gev litellm validate -c job.json
uv run gev litellm run -c job.json
uv run gev litellm fetch --job-id <service-job-id>
uv run gev litellm cancel --job-id <service-job-id>
```

For Python `fetch` and `cancel`, pass the generation result's `result.reference`.
A request ID alone does not identify the generating model, so retrieval and
cancellation with only an ID are rejected.

## Use fal.ai

`gev fal` calls the following three models through the queue API:

| Model | Purpose |
|---|---|
| `alibaba/qwen-image-3/text-to-image` | Image generation |
| `alibaba/qwen-image-3/edit` | Image editing |
| `kling/v4/flash/reference-to-video` | Video generation from reference images or videos |

```json
{
  "app_id": "alibaba/qwen-image-3/text-to-image",
  "parameters": {
    "prompt": "A small ceramic bird on a plain studio background",
    "seed": 42
  }
}
```

```bash
gev fal validate -c job.json
gev fal run -c job.json
gev fal fetch --job-id <service-job-id>
gev fal cancel --job-id <service-job-id>
gev fal upload reference.png reference.mp4
```

In `parameters`, fields such as `image_urls`, `video_urls`, `start_image_url`, and
URL fields inside `elements` accept local paths, public URLs, or uploaded input
objects. When the job runs, gevanni uploads the cached bytes to the CDN and
submits the resulting URL. Run `gev fal upload-input reference.png` to prepare an
`input` object explicitly.
The separate `gev fal upload` command sends bytes from CLI-local files to the service as multipart
data, and the service forwards them to fal. Uploaded files may be outside the service
root. For each successful file, `upload` writes the original path and CDN URL to stdout,
separated by a tab. Individual failures are reported on stderr; remaining files are
still processed, and any failure causes exit code 1.
CDN filenames are converted to ASCII, using a hash when no characters remain.
Local filenames are unchanged.
Uploads use a short-lived token obtained from the REST API to send to fal's CDN.
Files larger than 100 MiB use multipart uploads in 10 MiB parts.
If a CDN upload fails for a file of 100 MiB or less, it falls back to PUT against
a presigned URL returned by the REST API.

Specify `FAL_QUEUE_RUN_HOST` as a hostname without a scheme. When omitted, it uses
`queue.` followed by `FAL_RUN_HOST` (default `fal.run`). In Python, import `FalConfig`
from `gevanni.core` and pass it to `Session("fal", config=FalConfig(...))`.
Explicit `api_key` and `base_url` values take precedence over environment variables.
`upload_base_url` is the REST endpoint for CDN tokens and initiating fallback uploads;
it defaults to `https://rest.fal.ai`.
Set `output_expiration_seconds` to a positive integer to include an output lifetime
header in generation requests. These two settings are available only in Python
configuration and are not job API parameters.

For Python `fetch` and `cancel`, pass the generation result's `result.reference`.
The reference retains the request ID, model, and operation URLs returned by the API.
The CLI uses the job's `app_id` and does not require generation `parameters` or local
inputs. A cancellation acknowledgment alone is not treated as completion: the
provider's status is fetched before returning `cancelled`, an in-progress status,
or another status.

## License

gevanni is distributed under the [MIT License](LICENSE).
