# gevanni

gevanni provides a Python library for calling image, video, and other generation APIs
from Python and JSON jobs, a REST API that saves generated artifacts to a store, the
`gev` CLI, and a WebUI. Each provider API has its own subcommand: `gev gemini` for the
Gemini API, `gev vertex-ai` for Google Cloud Agent Platform (formerly Vertex AI),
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

Install the `server` extra to use the WebUI and REST API.
With pip, run the following in the Python environment you intend to use:

```bash
pip install 'gevanni[server]'
```

To install the CLI in an isolated environment, install it as a uv tool:

```bash
uv tool install 'gevanni[server]'
uv tool update-shell
```

After updating PATH, open a new terminal to use `gev`.
To import the library from Python, install it with pip or another installer in the
environment that runs your Python code. To use image helpers or read Topaz video
metadata as well, replace the package name above with `gevanni[server,media]`.
For just the Python library and the CLI that connects to a separate service,
install `gevanni` without extras. PyPI distributes wheels.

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

### Install with the Windows installer

On Windows, download and run `gevanni-X.Y.Z-setup.exe` for your chosen version from
[GitHub Releases](https://github.com/sync-dev-org/gevanni/releases). Network access is
required to install or update uv and download Python and dependencies.
The installer bundles the gevanni wheel and dependency version constraints and uses
uv to install `gevanni[server,media]` from that wheel.

On every installation, setup runs the
[official uv PowerShell installer](https://astral.sh/uv/install.ps1) to install or
update uv to the latest version and add it to PATH. If the script is blocked, setup
stops and shows instructions for installing uv manually.
Choose the Python version for gevanni's isolated tool environment; the default is
3.12. Only versions that have passed the project's full test suite are offered.
The installer has no Authenticode signature.

You can choose whether to save credentials for each provider in your Windows user
environment variables. All providers start with saving disabled. If you enable a
provider, all of its fields are required and replace any existing values. Variables
for providers you leave disabled are preserved. API key fields are masked.

| Provider | Environment variables |
|---|---|
| `gev gemini` | `GEMINI_API_KEY` |
| `gev fal` | `FAL_KEY` |
| `gev topaz` | `TOPAZ_API_KEY` |
| `gev openai` | `OPENAI_API_KEY` |
| `gev litellm` | `LITELLM_API_KEY`, `LITELLM_BASE_URL` |

For providers with default endpoints, setup does not show endpoint override fields.
`gev vertex-ai` uses Google ADC rather than an API key; prepare its credentials with
`gcloud auth application-default login`, as explained by setup.
Silent installation (`/S`) leaves environment variables unchanged.

After installation, open a new terminal to use `gev`.
Setup offers **Run gevanni in the background when I sign in**, initially unchecked.
If selected, gevanni starts immediately and whenever you sign in, without a console
or PowerShell window. It runs as your user without administrator privileges. The
Start menu shortcut opens `http://127.0.0.1:8716/` in your default browser. Silent
installation (`/S`) does not enable background mode.

Without background mode, the Start menu shortcut starts `gev serve` in a console
window and opens the WebUI. Closing that console stops the service. The service
root is `%USERPROFILE%\.gevanni`, the same root that `gev serve` uses without `--root`.
Provider credentials must be available
in the service process's environment. If you set credentials in a terminal, start
`gev serve` from that terminal. Sign out and back in after changing user environment
variables so background mode receives the updated credentials.

Background logs, including startup errors, are saved to
`%USERPROFILE%\.gevanni\logs\serve.log`. Each file rotates at 10 MiB, keeping three
older files (`serve.log.1` through `serve.log.3`). In Task Scheduler's Task Scheduler
Library, the task is named `gevanni-<your Windows SID>` (run `whoami /user` to find
your SID). It has no runtime limit and retries an abnormal exit up to three times,
one minute apart. To stop it, **Disable** the task first, then choose **End**. To
start it again, **Enable** it and choose **Run**. Ending the task forces the service
to stop; interrupted jobs recover when the service starts again.

To remove background mode, rerun setup with the option unchecked, or uninstall
gevanni. Setup and uninstall stop and remove only the task recorded by setup before
removing or replacing the tool environment.

Before changing an existing installation, setup tests background task registration
if you selected that option. A failed check stops setup without changing gevanni.
If a later installation step fails, setup restores the previous tool environment,
executables, selected environment variables, skill, shortcuts, installer files and
registration, and background task. Rollback also applies to silent setup. Updated uv,
downloaded Python installations, and uv's cache are kept. A skill installation error
also stops setup and restores the previous installation. Resolve the reported error
and retry, or clear **Install the gevanni skill for Claude Code** and run setup again.

Failure and recovery details are saved to `%USERPROFILE%\.gevanni\logs\installer.log`;
the preliminary task check uses `autostart-install.log` in the same directory.
If recovery cannot finish, setup keeps the backups beside their original paths and a
private recovery record under `%LOCALAPPDATA%\gevanni\installer-rollback`. The dialog
and log show the affected paths and a command to retry recovery. If setup succeeds
but cannot delete its backups, the installation stays successful and setup shows a
command to retry that cleanup.

Uninstalling removes gevanni's tool environment, its Start menu shortcut, its
installer registration, and only the environment variables that setup recorded as
having written. Generated artifacts and job records are kept by default.
To remove `%USERPROFILE%\.gevanni` as well, select the option to delete generated
artifacts and records, then confirm in the dialog. Stores in other directories
selected through Settings are preserved. Silent uninstallation preserves artifacts
and records. uv, Python installations managed by uv, and uv's cache are also kept.

## Claude Code skill

The package includes a `gevanni` skill that teaches Claude Code to choose models,
write job JSON, submit jobs with `gev`, and retrieve generated files. On macOS and
Linux, run this after installing gevanni and again after each update:

```bash
gev skill install
```

On Windows, the installer offers to install the skill, with installation selected
by default. Silent setup (`/S`) also installs it. You can run the same command
manually if you skipped that step or installed gevanni another way.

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
command when no skill is installed succeeds. The Windows uninstaller removes the
skill before removing the tool environment when setup recorded installing it,
using the Claude Code configuration directory recorded at installation.
Use `gev skill --help`, `gev skill install --help`, and
`gev skill uninstall --help` for examples and troubleshooting.

## Jobs, tasks, artifacts, and the store

A job is one submission accepted by the REST API. Submitting the same content again
creates a new job. The service expands `iterations` or a matrix into a sequence of
tasks, each representing one generation. A task has a number within its job, resolved
parameters and seed, a display label, submission attempts, and a provider reference.
Each output returned by a generation is an artifact, identified by its position
within the task. Two outputs remain separate artifacts even if their bytes match.

The service stores artifact bytes in a digestore store keyed by sha256 and keeps
job, task, and artifact records in `<root>/.gevanni/jobs.sqlite3`.
Artifact records contain the digest, MIME type, byte count, and extension information
provided by the provider. The store layout is `<first 2 characters>/<64-character sha256>`,
and inputs use the same store. At startup, the service selects one store in this order:
`--store-dir`, the saved setting, then `<root>/store`.
Use `gev serve --store-dir /data/shared-store` to select a store outside the root or
one shared with filmstrip.

A task is complete only after the service has stored all artifacts from that
generation and committed their list and task completion in SQLite. Provider
completion, store write failures, and record commit failures are reported separately.
A task remains incomplete if any artifact fails to save, and outputs from a new
submission attempt are not mixed with outputs from an earlier attempt.
Deleting a job or failing a generation does not remove bytes already in the store.

A job has `app_id`, `parameters`, and optional `iterations`, `max_concurrency`, and
`matrix_axes`. Generation jobs do not specify `output_dir`, `slug`, or an output
`version`. Use the export operations below when you need files in a directory.

There is no migration from roots using the old record format. Start with a new,
empty directory passed to `--root`. If the selected root contains old records, the
service explains why a new root is needed and stops startup without changing the
existing records.

## Use from Python

`gevanni.core` is the public entry point for calling providers. `gevanni.server`
handles job expansion, store writes, and the job queue; `gevanni.helper` provides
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
            print(artifact.mime_type, len(artifact.data))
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
Each artifact has `data` (bytes), a MIME type, and `extension_hint`.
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

Local inputs accept both path strings and objects referring to content in a store.
Python callers pass the store containing that content as `Session(..., store=store)`.

```python
from pathlib import Path

from digestore import Store
from gevanni.core import Job, Session

store = Store(Path("shared-inputs"))
with Path("reference.png").open("rb") as source:
    saved = store.put(source)
reference = {
    "digest": f"sha256:{saved.sha256}",
    "filename": "reference.png",
    "mime_type": "image/png",
}
job = Job.from_mapping(
    {"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "A bird", "images": [reference]}},
    base_dir=Path.cwd(),
)
session = Session("gemini", store=store)
session.validate(job)
```

Validation checks that a store was supplied, the content exists, the descriptor is
valid, and the model accepts the MIME type. `Store.materialize` provides a temporary
local path only while the input is being read and releases it afterward.
Job and task records, result JSON, and embedded image metadata retain the original
relative path or input object. Temporary materialized paths are not recorded.

Inspect validation failures through `JobValidationError.issues`, HTTP failures
through `APIError.status_code` and the provider's `code` and `message`, and transport
failures through `TransportError.kind`. Failures after acceptance carry
`AcceptedInteractionError.request_id`, `status`, `result`, and `cause`.
Catch all library exceptions with `GevanniError`. Provider failures and cancellations
are returned in `Result.status` rather than raised as exceptions.
Results, events, and exceptions redact known secrets.

The optional `on_event` argument to `Session.run` is a synchronous or asynchronous
callable that receives a `GenerationEvent`. `accepted` reports when the acceptance
ID becomes known; `submitted` reports when the creation request, including uploads,
has finished sending; `finished` reports when the result or exception is final.
Callers can associate events with their own generation records through a closure.
`Session.register_secrets(values)` adds secrets to redact, and `Session.secrets`
returns a copy of that set.

Python applications that expand a job into tasks can use `gevanni.server.Job` and
`gevanni.server.Session.expand(job)`. Each `GenerationUnit` in `plan.units` has a
`number`, a `label`, and a `job` and `parameters` containing the resolved values.
`await session.run_unit(unit)` runs that task's provider operation and returns bytes.
Use `unit.to_json()` and
`GenerationUnit.from_json(content, base_dir=..., context=...)` to serialize and reload
a task with secrets redacted. Reloading preserves the seed and input representation.
The service combines this expansion and provider access with concurrency limits,
storage, and SQLite commits. Applications that need the job queue and storage can
submit jobs through the REST API.

## Optional helpers

The service embeds JSON in image bytes before placing them in the store.
Client applications create thumbnails, contact sheets, comparison images, and result
JSON files when needed. Pass a source path for reading and a separate destination
to the public operations in `gevanni.helper`.

| Operation | Input and output |
|---|---|
| `write_contact_sheet(paths, path=..., mime_types=...)` | A JPEG arranging two or more still images at half their dimensions |
| `write_thumbnail(source, path=..., mime_type=...)` | A JPEG with a maximum long edge of 1024px |
| `write_comparison(source, output, path=..., source_mime=..., output_mime=...)` | A JPEG with centered square crops of the input and output side by side |
| `build_result_record(job, result, provider=..., secrets=..., store=...)` | A record for reproducing one generation |
| `write_result_json(record, path=..., secrets=...)` | A JSON file containing the supplied generation record |
| `embed_result_metadata(data, record, secrets=...)` | PNG/JPEG bytes with the record embedded |

```python
from pathlib import Path

from gevanni.helper import write_thumbnail

with store.materialize(saved.sha256, suffix=".png") as source:
    report = write_thumbnail(source, path=Path("preview.jpg"))
```

Treat paths materialized from the store as read-only and choose a separate path
for helper output. Helpers that create files return `HelperReport.paths` and
`warnings` without changing the original generation status.
Image helpers use OpenCV from the `media` extra, and embedding uses Pillow.
They return warnings when the extra is missing or an image cannot be processed.

Embedded metadata uses `schema: "gevanni.result"` and `schema_version: 3`.
The record contains the job needed to reproduce the task that created the image,
the seed, submission and completion times, input sha256 digests and descriptors,
the provider reference and metadata, and `generator`.
`generator` contains `name: "gevanni"`, the package `version`, `provider`, and `model`.
ASCII JSON is stored in PNG iTXt under the keyword `gevanni`, or in JPEG Exif
`UserComment`. Compressed image data is not re-encoded, and secrets and temporary
materialized paths are excluded. If size or format prevents embedding, the original
bytes and a warning are returned, and the service stores those bytes.
The store key is the sha256 of the bytes after embedding.

| Record format | `schema_version` | Main structure |
|---|---|---|
| v0.14.0 embedded metadata | `1` | `input_files` with path inputs |
| v0.15.0 embedded metadata | `1` | `input_files` with path and store inputs |
| Old storage format from v0.16.0 onward | `2` | `input_files` with path and store inputs |
| Job / task / artifact records | `3` | One task's record, without output destination settings |

## Use the REST API

Install server dependencies with the optional `server` extra.

```bash
gev serve --root ./workspace
```

`--root` defaults to `~/.gevanni` in your home directory, `--host` to `127.0.0.1`, and `--port`
to `8716`. `--store-dir` selects the store for inputs and artifacts. If omitted, the
saved setting is used, falling back to `<root>/store` when no setting exists.
`--max-concurrency` limits the number of tasks running across the service and defaults
to 8. The service enforces this limit together with each job's `max_concurrency` and
holds a slot through provider submission, completion polling, image embedding,
store writes, and the SQLite commit. Listing jobs, checking status, and cancellation
remain available while waiting. Deleting a running job returns HTTP 409.
The service runs in one process and stops active operations before closing sessions
on shutdown. Exiting the process or pressing Ctrl-C in the CLI does not cancel
generation at the provider.

Set provider credentials in the environment of the process that starts the service.
For example, set the Gemini API key before starting it:

```bash
export GEMINI_API_KEY='<your-api-key>'
gev serve --root ./workspace
```

In PowerShell, use `$env:GEMINI_API_KEY = '<your-api-key>'` instead of `export`.
The CLI does not read provider credentials. Listing models, retrieving schemas, and
validating jobs require neither credentials nor provider endpoints.
Core and the REST client CLI work without the `server` extra.

| Operation | HTTP | Response |
|---|---|---|
| Read settings | `GET /api/settings` | Display language, saved store location, active location, and selection source |
| Save settings | `PUT /api/settings` | Updated settings, active store location, and selection source |
| List providers | `GET /api/providers` | `{"providers": [...]}` |
| List models | `GET /api/providers/{provider}/models` | `{"models": [...]}` |
| Parameter schema | `GET /api/providers/{provider}/schema?model=<app_id>` | JSON Schema |
| Validate a job | `POST /api/providers/{provider}/jobs/validate` | `{"status":"valid","app_id":"..."}` |
| Submit a job | `POST /api/providers/{provider}/jobs` | HTTP 202 with `id` and `status_url` |
| List jobs | `GET /api/jobs` | `jobs`, newest first |
| Status and artifacts | `GET /api/jobs/{id}` | Job and `tasks` in numeric order |
| Cancel | `POST /api/jobs/{id}/cancel` | Updated status and results for each task |
| Explicit fetch | `POST /api/jobs/{id}/fetch` | Fetch and storage results for incomplete tasks |
| Retry incomplete tasks | `POST /api/jobs/{id}/retry` | HTTP 202 with the next action for each task |
| Delete job records | `DELETE /api/jobs/{id}` | HTTP 204 |
| Retrieve an artifact | `GET /api/jobs/{id}/tasks/{task}/artifacts/{number}` | Bytes with the recorded MIME type |
| Export artifacts | `POST /api/jobs/{id}/export` | `id` and `files` with paths relative to the root |
| Upload input | `POST /api/uploads` | HTTP 201 with `input` and `size_bytes` |
| Retrieve a file under the root | `GET /api/files/{path}` | File bytes |
| Upload to the fal CDN | `POST /api/providers/fal/uploads` | HTTP 201 with `url` |
| Estimate Topaz costs | `POST /api/providers/topaz/jobs/estimate` | Provider JSON |
| Topaz credit balance | `GET /api/providers/topaz/credits` | Provider JSON |

Display language and store location settings are saved in the same SQLite database
as job records. `PUT /api/settings` changes only the supplied keys, for example
`{"language":"en","store_dir":"/data/shared-store"}`. A `null` value clears a setting.
`language` accepts a nonempty string, and `store_dir` accepts an absolute path string.
Invalid values return HTTP 422 without saving any changes. The store directory does
not need to exist when the setting is saved.

For example, GET and PUT return:

```json
{
  "language": "en",
  "store_dir": {
    "saved": "/data/shared-store",
    "active": "/data/workspace/store",
    "source": "default"
  }
}
```

`source` is `option` for `--store-dir`, `settings` for a saved setting, or `default`
for the `store` directory under the root. Saving a store location takes effect at the
next startup; the service continues to use its current store. It does not copy bytes
from the previous store or read that store after switching. Artifacts and inputs
found only in the previous store remain unavailable until you copy them to the new
store. Saving settings does not change job records.

```bash
curl --get http://127.0.0.1:8716/api/providers/fal/schema \
  --data-urlencode 'model=alibaba/qwen-image-3/edit'
curl http://127.0.0.1:8716/api/providers/gemini/jobs/validate \
  -H 'Content-Type: application/json' \
  -d '{"app_id":"gemini-nano-banana-2.1","parameters":{"prompt":"A bird"}}'
```

The service validates every task before submission and resolves local input paths
against the root. Inputs that resolve outside the root after following symlinks are
rejected. Input objects are resolved in the configured store, even when that store
is outside the root.

The service's acceptance `id` is distinct from the provider's `request_id`.
GET `status_url` to retrieve status and committed artifacts without waiting for other
tasks to finish. Tasks have `number`, `label`, `parameters`, `status`, `attempts`,
`provider_result`, `artifacts`, `error`, `cancellation`, and `helper_warnings`.
Artifacts have `number`, `digest`, `mime_type`, `size_bytes`, `extension_hint`, `url`,
and a download `filename`. External outputs have a `receipt` instead of bytes.
File retrieval materializes a path from the store and holds it until the response
has finished sending. Range requests use the same path.

Job status is derived from its tasks: `running` while processing, `completed` when
all tasks complete, `partial_failure` when completed tasks and failures coexist, and
`failed` when failures occur with no completed tasks. When no operations are running
but incomplete tasks remain, statuses such as `interrupted` are returned.
A task whose provider operation completed but whose bytes could not be saved becomes
`storage_failed`; a record commit failure becomes `record_failed`. The provider's
status remains in `provider_result`.

Retry processes only incomplete tasks in the same job without expanding parameters
or seeds again. Tasks whose results can be fetched by reference continue fetching
without starting a new generation. Tasks that submit a new generation record a new
submission attempt. An explicit retry clears the job's cancellation request.
Duplicate retries do not start the same task twice.
Cancellation marks unsubmitted tasks as `not_submitted` and uses provider cancellation
for accepted generations. Completed task results are preserved, and cancellation
results and exceptions are returned for each task.

Deletion removes job, task, and artifact records, ending retrieval, retry, and export
for that ID. Deleted jobs stay deleted after restart; store bytes and other jobs
are preserved. Deleting or explicitly fetching a running job returns HTTP 409.

After restart, the service preserves completed tasks and automatically recovers
incomplete ones. Tasks with acceptance references continue fetching. Tasks known
not to have been sent, and tasks whose acceptance references could not be recorded,
are submitted. In the latter case, an earlier acceptance by the provider can cause
duplicate generation and charges.
For an interrupted Topaz upload, the service checks status by reference. It continues
fetching if processing has advanced; if the upload is still pending or the next step
cannot be determined, it attempts cancellation before resubmitting.
Recorded parameters, seeds, and input representations are preserved. If secrets
needed for resubmission cannot be restored, the task is not sent and the reason is
reported, while recovery continues for other tasks.

```bash
gev_job_id=... # Replace with the acceptance ID
curl "http://127.0.0.1:8716/api/jobs/${gev_job_id}"
curl -X POST "http://127.0.0.1:8716/api/jobs/${gev_job_id}/retry"
curl -X POST "http://127.0.0.1:8716/api/jobs/${gev_job_id}/fetch"
curl -X POST "http://127.0.0.1:8716/api/jobs/${gev_job_id}/cancel"
curl -X DELETE "http://127.0.0.1:8716/api/jobs/${gev_job_id}"
```

Input upload accepts a multipart `file` field. The response's `input` is an object
with `digest: "sha256:<hex>"`, the original `filename`, and `mime_type`.
Pass this object in job fields such as `images`, `videos`, `documents`, OpenAI `image`,
fal input URL fields, or Topaz `source_path`.
The WebUI preserves the object through editing, restoring settings, and exporting
job JSON.

```bash
curl http://127.0.0.1:8716/api/uploads -F 'file=@reference.png'
```

Missing jobs or artifacts return HTTP 404; retrieving a file outside the root
returns HTTP 403. Job validation failures return HTTP 422 with
`error.type: job_validation`, while invalid request structures return HTTP 422 with
`error.type: request_validation`. Both report locations and reasons in `issues`.
Responses and records redact known secrets. Open `/docs` for the OpenAPI UI.

To create an app from Python, install the server extra and use
`from gevanni.server import create_app` with `create_app(Path("workspace"))`.

## Export artifacts to a directory

Specify a job to copy its committed artifact bytes to a directory under the service
root.

```bash
gev gemini export --job-id <service-job-id> --directory exports
curl -X POST "http://127.0.0.1:8716/api/jobs/${gev_job_id}/export" \
  -H 'Content-Type: application/json' -d '{"directory":"exports"}'
```

`--directory` and the JSON `directory` field are relative paths resolved against the
service root, not directories on the machine running the CLI. Exported files use
`exports/<job ID>/<task number>-<artifact number>.<extension>`.
Extensions use the same MIME and provider information as downloads.
A successful response is
`{"id":"<job ID>","files":["exports/<job ID>/1-1.png", ...]}`.
`files` contains paths relative to the root in task and artifact order.
Artifacts containing only external output receipts are excluded; `files` is empty
when there are no applicable bytes.

Export does not call providers or change task status or store bytes.
If any destination file already exists, the operation returns HTTP 409 without
writing any files. Choose another directory to export again.
Destinations outside the root or using symlinks return HTTP 403.
Existing files and the store are preserved even if an export fails partway through.

Use `download` to save one artifact to a file on the CLI machine:

```bash
gev gemini download --job-id <service-job-id> --task 1 --artifact 1 --output image.png
```

`download --output` specifies a new file on the CLI machine and does not overwrite
existing files. The WebUI's job JSON export prepares a new job with the same settings;
it is separate from exporting artifact bytes.

## Use the WebUI

Start `gev serve --root ./workspace` and open `http://127.0.0.1:8716/` in a browser
to use Playground. The UI and REST API share the same address and port.
Playground has a home page (`/`) with all job history and recently used models,
a Models page (`/models`) for searching and selecting models, a page for each model
(`/models/<provider>/<model>`), a result page for each job (`/jobs/<job ID>`), and
a Settings page (`/settings`) for display language and store location.
Use the menu on the left to open Home, Models, or Settings.
The distribution includes a built WebUI, so only Python and the `server` extra are
needed. You do not need Node.js, npm, or a separate WebUI build.

## Access from another machine on your tailnet

You can use the WebUI from a browser on another machine in your tailnet.
gevanni listens on `127.0.0.1`, and Tailscale Serve on the same host provides an HTTPS
entry point. The WebUI, REST API, inputs, and generated files are served through that
single entry point. For localhost access on the same host, use the startup and
operation instructions above.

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
Also verify access to the WebUI, API, and files through the same entry point from
both authorized and unauthorized devices.
See [how grants work](https://tailscale.com/docs/features/access-control/grants/grants-explained),
[grant syntax](https://tailscale.com/docs/reference/syntax/grants), and
[policy tests](https://tailscale.com/docs/reference/syntax/policy-file#tests).

Run the following on the host running `gev serve --root ./workspace`.
If Tailscale prompts you to enable HTTPS, follow its instructions.

```bash
tailscale serve --bg --https=443 http://127.0.0.1:8716
tailscale serve status
```

Open the HTTPS URL shown by `serve status` in a browser on an authorized device.
If you change the `gev serve` port, update Serve's forwarding destination as well.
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

Generation, validation, and provider operations are REST clients for an already
running `gev serve`. The CLI process does not read provider credentials; the service
uses them. If the service cannot be reached, the command fails and shows the endpoint
and instructions for starting `gev serve`. Help, `gev --version`, and
`gev <provider> models` work offline without credentials or a running service.

Start with `gev --help` for JSON examples and troubleshooting. Each provider's help
names the environment variables needed by the service and explains model selection.
Each operation's help includes examples, option defaults, and related commands.
The `models` command prints the app IDs registered in the installed CLI version;
the running service's Playground Models page shows parameter fields and can export
a JSON job.

```bash
gev --version
gev litellm --help
gev litellm models
gev litellm run --help
```

The service URL is selected in this order: `--server <URL>`, the
`GEVANNI_SERVER_URL` environment variable, then `http://127.0.0.1:8716`.
Supply jobs as JSON files, writing relative input paths against the service root.
The CLI sends job paths unchanged; the service rejects paths outside the root.
Place a job exported by the WebUI under the root and pass it to `run` to submit a new
job with the same model, parameters, and inputs.
`validate` uses the same service root and store to validate the entire job without
calling a provider.

```bash
gev serve --root ./workspace
# Run these from another terminal
gev gemini validate -c workspace/job.json
gev gemini run -c workspace/job.json
gev gemini fetch --job-id <service-job-id>
gev gemini cancel --job-id <service-job-id>
gev gemini retry --job-id <service-job-id>
gev gemini export --job-id <service-job-id> --directory exports
gev gemini delete --job-id <service-job-id>
gev vertex-ai validate -c workspace/job.json
gev vertex-ai run -c workspace/job.json --server http://127.0.0.1:8716
gev vertex-ai fetch --job-id <service-job-id>
gev vertex-ai cancel --job-id <service-job-id>
```

`run` writes the acceptance ID to stderr and retrieves status until service processing
finishes. CLI generations use the same acceptance records and concurrency limits as
the WebUI. `--iterations` (`-n`) and `--max-concurrency` override the submitted job's
values. Ctrl-C stops the CLI's wait, prints the acceptance ID, and exits.
Explicitly cancel generation with `cancel --job-id`.
`fetch` and `cancel` use the job and provider references recorded by the service.

`delete --job-id` removes one job and its task and artifact records from the service's
history, then prints the deleted job's ID. Files in the service store are preserved.
If the service is still processing the job, deletion fails: use `cancel --job-id`
first or wait for processing to finish, then delete the job. An unknown job ID fails
with a not-found error. Use `gev <provider> delete --help` for examples.

If the CLI cannot reach the service, start `gev serve` in another terminal and match `--server`
or `GEVANNI_SERVER_URL` to its listening address and port. For missing credentials,
set the variables listed by `gev <provider> --help` before starting the service.
On Windows, open a new terminal after changing user environment variables, then
start the service there. For corporate proxy TLS certificate errors, gevanni's
provider connections use the OS certificate store; have your administrator install
the corporate root certificate. For uv installation, use
`uv --system-certs tool install 'gevanni[server,media]'`.
If the current directory is not writable, omit `--root` to use `~/.gevanni`, or
choose a writable root explicitly.

`fetch` and `cancel` do not accept `--request-id`, `--config`, or `--store-dir`.
`run`, `validate`, and `estimate` also do not accept `--store-dir`.
`--job-id` is the service's acceptance ID, distinct from the provider's `request_id`
in the result. For `run`, `fetch`, `cancel`, and `retry`, stdout contains one final JSON
result with `id`, overall `status`, and the status and artifacts of each task.
Artifact `url` values point to the service's
retrieval endpoints; store file paths are not returned.
Image metadata embedding warnings are written to CLI stderr.

Example image job (include `images` when using reference images):

```json
{
  "app_id": "gemini-nano-banana-2.1",
  "parameters": {
    "prompt": "A friendly robot in a sunlit workshop",
    "images": [
      "./reference.png"
    ],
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

`images` and `videos` are arrays of local file paths or input descriptors, with their
content sent as inline data. Relative generation input paths are resolved against
the service root. For the Interactions API, `seed` is passed as
`generation_config.seed` when supplied. Image models in `gev vertex-ai` do not support
`seed`; supplying it causes a validation error before any API call.
Image generation in `gev gemini` continues to accept `seed`.
Video requests use `background: true` and `store: true`.

Image options for both subcommands:

| Model | `aspect_ratio` | `image_size` | Video input (`videos`) |
|---|---|---|---|
| `gemini-nano-banana-2.1` | 14 ratios | `1K`, `2K`, `4K` | Yes |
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
    "prompt": "A warm acoustic folk song at 100 BPM, about 60 seconds long, with gentle vocals.",
    "images": [
      "./reference.png"
    ]
  }
}
```

`images` contains optional local reference images. Set `app_id` to
`lyria-3-clip-preview` to use the model for shorter clips.
`gev gemini` also accepts `app_id: lyria-3.5`, with up to 10 images.
This image count limit does not apply to the other two Lyria models.
`prompt` is required; describe BPM and duration in the prompt text.
Relative image paths are resolved against the service root and sent as inline data.
The image input format follows
[Google's Lyria 3 generation examples](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/music/generate-music).
Both `gev vertex-ai` models use `GOOGLE_CLOUD_LOCATION=global`.
`gev vertex-ai` calls the Interactions API with `stream: true` and `store: false`,
consuming the SSE response to completion. `gev gemini` uses no streaming for Lyria
and sends the prompt and optional images in `input`.
Both save MP3 audio and UTF-8 lyrics and captions as artifacts in the store.
Each text content becomes one artifact; lyrics and captions arriving in the same
content are not split or modified. Music responses without audio are errors.
For `gev vertex-ai`, a stream ending before `interaction.complete` is also an error.

`run` asks the service to handle generation through storage; `fetch` retrieves an
accepted, incomplete generation once. An incomplete `fetch` creates no files and
returns `status: in_progress`. `fetch` and `cancel` use service records and do not
require a local job file.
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
          "digest": "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
          "mime_type": "image/png",
          "size_bytes": 12345,
          "url": "/api/jobs/service-job-id/tasks/1/artifacts/1",
          "filename": "service-job-id-1-1.png"
        }
      ]
    }
  ]
}
```

The CLI leaves job files unchanged; acceptance and provider references are recorded
in the service's SQLite database. Save `id` for later `fetch --job-id` and
`cancel --job-id` calls.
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
gev serve --root ./workspace
```

Your account needs permission to use the Agent Platform API in the target project.
Credentials remain in files managed by gcloud; gevanni reads ADC through `google-auth`.
It refreshes access tokens before requests as needed, including during long generation
waits. gevanni does not write credentials to files or a keychain.
Set the Gemini generation API key in `GEMINI_API_KEY` in the environment of the process
that starts `gev serve`. The service redacts API keys and access tokens from responses,
and the CLI displays those responses.
`validate`, fal `upload`, and Topaz `estimate` and `credits` are also REST clients of
the service. Pass fal and Topaz credentials to the `gev serve` process as well.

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
The default `seed` is 2 for Bloom 2 and 1 for Bloom Creative and Bloom Realism.

```json
{
  "app_id": "topaz/bloom-2",
  "parameters": {
    "source_path": "input.png",
    "output_format": "png"
  }
}
```

Regular video models submit to `video/`, then accept and upload the source.
For these jobs, specify the local source and output dimensions as follows:

```json
{
  "app_id": "topaz/proteus",
  "parameters": {
    "source_path": "input.mp4",
    "output_width": 1280,
    "output_height": 720
  }
}
```

Explicit input dimensions, frame rate, frame count, duration, file size, and container
are preserved; missing values are read from the local video. Reading video metadata
and estimating image costs require the `media` extra.
Without that extra, importing the library, retrieving model schemas, and validating
jobs with all video metadata supplied still work.
Install the `media` extra in the service environment for generation as well, using
`pip install 'gevanni[server,media]'` or
`uv tool install --reinstall 'gevanni[server,media]'`, then start
`gev serve --root ./workspace`.

```bash
gev topaz validate -c job.json
gev topaz estimate -c job.json
gev topaz credits
gev topaz run -c job.json
gev topaz fetch --job-id <service-job-id>
gev topaz cancel --job-id <service-job-id>
```

`gev topaz estimate` also accepts an input descriptor in `source_path`.
Store and local inputs use the service's configuration. Image dimensions are read
by the service, which needs the `media` extra for image estimates.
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
The service records the external output receipt and task completion in SQLite.
Artifacts containing only receipts are excluded from exported files.
To fetch an external output later, pass its `Result.reference`, which retains the
external destination, to `Session.fetch`.
The CLI's `fetch` uses the provider reference recorded by the service, so it can save
the receipt without OpenCV even after the original input video has been deleted.
Image API `credits` consumption is retained in `Result.metadata` for `run` and `fetch`.
Each video model also has an express ID ending in `/express`, such as
`topaz/proteus/express`, which always submits to `video/express`. Both kinds of model
reject the `express` parameter. Express models accept a local `source_path` without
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
`image_size` accepts `1K`, `2K`, or `4K` for Nano Banana and Pro Image, and only
`1K` for Flash Lite Image. Its `/edit` models also require `image`, containing 1–16
local PNG, JPEG, or WebP files. Supplied dimensions are sent as JSON fields for
generation and multipart fields for editing; omitted dimensions are left out.

| Model | API used | Subcommand with the same definition |
|---|---|---|
| `gemini-nano-banana-2.1` (image) | Images API generation | — |
| `gemini-3-pro-image` (image) | Images API generation | — |
| `gemini-3.1-flash-lite-image` (image) | Images API generation | — |
| `gemini-omni-1.2-flash` (video) | Interactions API | `gev gemini` |
| `gpt-image-2.5-sunburst` (image) | Images API | `gev openai` |
| `gpt-image-2.5-flare` (image) | Images API | `gev openai` |
| `gpt-image-2` (image) | Images API | `gev openai` |

Each image model also has an editing model with `/edit` appended to its ID, such as
`gemini-nano-banana-2.1/edit` or `gpt-image-2/edit`. Generation models accept no source
image fields and always use `images/generations`. Editing models require source
images and always use `images/edits`. GPT Image editing accepts either local files
in `image` or URL references in `images`, with exactly one of those fields supplied.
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
URL fields inside `elements` accept public URLs, local file paths, or input descriptors.
gevanni uploads local inputs to the CDN and submits the resulting URLs.
Relative generation paths are resolved against the service root.
The `upload` command sends bytes from CLI-local files to the service as multipart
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
