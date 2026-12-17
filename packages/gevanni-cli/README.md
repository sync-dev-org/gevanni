# gevanni-cli

The `gev` command and a Python client library for the gevanni REST API. The only runtime dependency is an HTTP client.

## Run gev

Install the CLI and the standard gevanni server from PyPI in your Python
environment.

```sh
python -m pip install 'gevanni[server]' gevanni-cli
```

For this example, set `GEMINI_API_KEY` in the server's environment before
starting it. Listing models and validating jobs work without the key.

```sh
gevanni serve --root ./workspace
```

In a second terminal with the same Python environment active, set the server
URL and list providers and models.

```sh
export GEVANNI_SERVER_URL=http://127.0.0.1:8716
gev providers
gev gemini models
```

Pass `--server URL` to select an endpoint for one command. Save this image job
as `job.json`.

```json
{
  "app_id": "gemini-nano-banana-2.1",
  "parameters": {"prompt": "A friendly robot in a sunlit workshop"}
}
```

```sh
gev gemini validate -c job.json
gev gemini run -c job.json --out ./generated
```

`run` saves the generated files and `job.json` under `./generated/JOB_ID/`.

Put local paths in the model's file input fields. `validate` and `run` resolve
relative paths from the job JSON's directory and upload those files before they
send the job. To prepare an input explicitly, run `gev PROVIDER upload-input FILE`
and put the returned `input` object in the job.

Use `gev PROVIDER --help` to see other operations. Run `gev skill install` after
installing or updating the CLI to use its bundled Claude Code Skill.

## Job history and recovery

The standard server's job IDs expire when its process stops. Artifact URLs
remain valid for 24 hours after the server finishes writing the files. Durable
job history requires a gevanni-webui backend. In a setup with that backend,
set `GEVANNI_SERVER_URL` to its API URL. `delete --job-id` removes one history
record when the server keeps history. The standard server reports that it has
no history record to delete.

Use `gev PROVIDER fetch --job-id JOB_ID` to inspect current task states. After
a standard server restart, use `retry` with a saved `job.json` that contains the
provider reference, or pass the provider reference directly. Recovery works
while the provider can still return the result.

```sh
gev fal retry --job-record ./generated/JOB_ID/job.json
gev fal retry --job-id JOB_ID --task 2 --out ./generated
gev fal retry --reference '{"request_id":"REQUEST_ID","model":"fal-ai/MODEL"}'
```

`--job-record` saves files beside the record and updates it. With `--job-id`, the
server must still know the job, and the command saves files and `job.json` under
the job ID in the output directory. Omit `--task` to recover unsaved tasks with
typed references. `--reference` uses the fields returned by the provider and writes
the artifacts and `result.json` in `request-<SHA-256 of the UTF-8 request_id>/`.
Recovery preserves existing artifacts and never submits a new job.

## Use the Python client

```python
import json
from pathlib import Path

from gevanni_cli import Client


async def submit_and_inspect(server_url, api_key, metadata):
    job_file = Path("job.json")
    job = json.loads(job_file.read_text(encoding="utf-8"))
    async with Client(server_url, api_key=api_key) as client:
        job = await client.upload_job_inputs("gemini", job, base_dir=job_file.parent)
        await client.validate_job("gemini", job, client_metadata=metadata)
        accepted = await client.submit_job("gemini", job, client_metadata=metadata)
        return await client.get_job(accepted["id"])


async def export(server_url, api_key, job_id):
    async with Client(server_url, api_key=api_key) as client:
        return await client.export_job(job_id, out=Path("generated"))
```

`upload_job_inputs` returns a new job with local file paths replaced by upload
descriptors. It resolves relative paths against `base_dir`, which defaults to
the current working directory.

`iter_events(job_id)` yields JSON snapshots from one SSE connection. After
a disconnect, call `get_job(job_id)` before subscribing again.
`recover_result(provider, reference, *, origin=None)` retrieves an accepted
provider result. The optional `origin` identifies the original `job_id`,
`task_number` and `attempt_id` and can include `record` and `client_metadata`.
`cancel_request(provider, reference)` requests cancellation using the same
typed provider reference.
`download_artifact(job_id, task, number)` yields bytes. `export_job` writes
those bytes and `job.json` to the local output directory and returns their paths.

The same client provides `upload_input`, `cancel_job`, `delete_job`,
`list_providers`, `list_models`, `get_schema`, `fal_upload`, `topaz_estimate`, and
`topaz_credits`. The caller supplies the server URL and any credentials.

`Client` sends a nonempty `api_key` unchanged in the Bearer header. If the HTTP
client cannot send the value, constructing `Client` raises
`gevanni_cli.InvalidAPIKeyError` (a `ValueError`) before any request. Check for
trailing spaces or tabs, line breaks and non-ASCII characters.

The backend must keep credentials out of responses, including errors and
events. The client preserves the text of job IDs, paths and diagnostics even
when words in them also occur in the key.
