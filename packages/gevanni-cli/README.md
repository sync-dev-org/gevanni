# gevanni-cli

The `gev` command and a Python client library for the gevanni REST API. The only
runtime dependency is an HTTP client.

- Documentation (in Japanese): https://sync-dev-org.github.io/gevanni/guide/
- Repository: https://github.com/sync-dev-org/gevanni

## Run gev

Install the CLI and the standard gevanni server from PyPI in your Python
environment:

```sh
python -m pip install 'gevanni[server]' gevanni-cli
```

Set `GEMINI_API_KEY` in the server's environment for this example, then start
the server. Listing models and validating jobs work without the key.

```sh
gevanni serve
```

In a second terminal with the same Python environment active, set the server
URL and list the models. Pass `--server URL` to use another server for one
command.

```sh
export GEVANNI_SERVER_URL=http://127.0.0.1:8716
gev gemini models
```

Save this job as `job.json`, then validate and run it:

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
Put local file paths in the model's input fields; `validate` and `run` upload
them before they send the job. Use `gev PROVIDER --help` for other operations.
See [First generation](https://sync-dev-org.github.io/gevanni/guide/first-generation.html)
and [Jobs](https://sync-dev-org.github.io/gevanni/guide/jobs.html).

## Claude Code skill

On macOS and Linux, run this command after installing `gevanni-cli` and again
after each update:

```sh
gev skill install
```

See [Claude Code skill](https://sync-dev-org.github.io/gevanni/guide/claude-code.html).

## Job history and recovery

The standard server's job IDs expire when its process stops. Use
`gev PROVIDER fetch --job-id JOB_ID` while the server runs. After a restart,
`retry` recovers results that the provider accepted, from a saved `job.json` or
a provider reference, and never submits a new job:

```sh
gev fal retry --job-record ./generated/JOB_ID/job.json
gev fal retry --reference '{"request_id":"REQUEST_ID","model":"fal-ai/MODEL"}'
```

Durable job history requires a gevanni-webui backend; set `GEVANNI_SERVER_URL`
to its API URL. See [Recovery](https://sync-dev-org.github.io/gevanni/guide/recovery.html)
and [Results](https://sync-dev-org.github.io/gevanni/guide/results.html).

## Use the Python client

```python
import json
from pathlib import Path

from gevanni_cli import Client


async def submit_and_export(server_url):
    job_file = Path("job.json")
    job = json.loads(job_file.read_text(encoding="utf-8"))
    async with Client(server_url) as client:
        job = await client.upload_job_inputs("gemini", job, base_dir=job_file.parent)
        await client.validate_job("gemini", job)
        accepted = await client.submit_job("gemini", job)
        async for snapshot in client.iter_events(accepted["id"]):
            print(snapshot["status"])
        return await client.export_job(accepted["id"], out=Path("generated"))
```

The client also lists providers, models, and schemas; uploads inputs; cancels
and deletes jobs; recovers or cancels accepted generations by provider
reference; downloads artifacts; and calls the fal and Topaz operations. See
[Use from Python](https://sync-dev-org.github.io/gevanni/guide/python.html#client).

Import the client exceptions from `gevanni_cli`.

| Exception | What the client knows |
| --- | --- |
| `ServiceError` | The backend returned an unsuccessful HTTP status. Read `status_code` even if the error body was unreadable. |
| `ServiceConnectionError` | Communication failed before an HTTP status arrived or while receiving a successful response. |
| `ServiceResponseError` | The HTTP status indicates success, but the response is unusable. Read `status_code` for the status received. |

`Client` sends `Accept-Encoding: identity` and raises `ServiceResponseError`
for successful responses with any other content encoding.

After a submission raises `ServiceConnectionError`, send that submission
again only if `request_not_sent` is `True` for the submission itself.
The flag covers one HTTP request. Earlier requests in the same operation,
such as file uploads, may already have succeeded. The default transport sets
it to `True` only when it fails to establish or acquire a connection before
sending that request. A client created with `transport=` always reports
`False`. When it is `False` and you know the job ID, call `get_job(job_id)`.
If you have no job ID, tell the user that resubmitting may create another job.

Custom transports passed via `transport=` should report communication
failures, including stream read failures, by raising an `httpx.RequestError`
subclass such as `httpx.ReadError`.
Before a status arrives and while reading a successful response, `Client`
passes other exceptions through unchanged. If reading an unsuccessful
response fails, `ServiceError` reports only the HTTP status and keeps the
read exception in `__cause__`.

`Client` checks successful JSON responses after the body read returns.
A communication failure while closing the response during that read raises
`ServiceConnectionError` with `request_not_sent=False`. An unsuccessful
status still yields `ServiceError`. If only `Client` shutdown fails, the
original exception propagates. Completed requests may already have taken
effect.

Cleanup preserves failures and cancellations the library has received.
A new `asyncio` cancellation during cleanup also propagates. If your code
closes an iterator with `aclose()` or `contextlib.aclosing`, the iterator
cannot see an exception raised by your loop body.

When upgrading, use `except ServiceConnectionError` in place of
`except httpx.RequestError` for communication failures during a request.
Handle errors from `Client` shutdown separately. Use
`except ServiceResponseError` in place of `except json.JSONDecodeError` for
malformed successful responses and in place of `except ServiceError` for
an unexpected SSE media type. Existing `except ValueError` handlers still
catch `ServiceError` and `ServiceResponseError`. Catch
`ServiceConnectionError` separately.
