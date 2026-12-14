# gevanni-cli

The `gev` command and a Python client library for the gevanni REST API. The only runtime dependency is an HTTP client.

## Run gev

Set `GEVANNI_SERVER_URL` to your gevanni-webui backend URL, or pass `--server`
to select an endpoint for one command.

```sh
gev providers
gev gemini models
gev gemini validate -c job.json
gev gemini run -c job.json --out ./generated
```

Put local paths in the model's file input fields. `validate` and `run` resolve
relative paths from the job JSON's directory and upload those files before they
send the job. To prepare an input explicitly, run `gev PROVIDER upload-input FILE`
and put the returned `input` object in the job.

Use `gev PROVIDER fetch --job-id JOB_ID` to inspect current task states. Use
`retry` to recover results that a provider already accepted.

```sh
gev fal retry --job-record ./generated/JOB_ID/job.json
gev fal retry --job-id JOB_ID --task 2 --out ./generated
gev fal retry --reference '{"request_id":"REQUEST_ID","model":"fal-ai/MODEL"}'
```

The first two forms save files in the original job directory and update
`job.json`. Omit `--task` to recover the job's unsaved tasks with typed
references. The third form uses the fields returned by the provider and writes
the artifacts and `result.json` in `request-<SHA-256 of the UTF-8 request_id>/`.
Recovery preserves existing artifacts and never submits a new job.

Use `gev PROVIDER --help` to see other operations. Run `gev skill install` after
installing or updating the CLI to use its bundled Claude Code Skill.

## Use the Python client

```python
from pathlib import Path

from gevanni_cli import Client


async def submit_and_inspect(server_url, api_key, job, metadata):
    async with Client(server_url, api_key=api_key) as client:
        await client.validate_job("gemini", job, client_metadata=metadata)
        accepted = await client.submit_job("gemini", job, client_metadata=metadata)
        return await client.get_job(accepted["id"])


async def export(server_url, api_key, job_id):
    async with Client(server_url, api_key=api_key) as client:
        return await client.export_job(job_id, out=Path("generated"))
```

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
