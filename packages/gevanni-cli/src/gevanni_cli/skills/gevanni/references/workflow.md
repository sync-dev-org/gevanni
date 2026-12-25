# Service, models, and generation

## Connect to a server

Check `gev --version` and `gev --help`. For a local standard server, install
`gevanni[server]` and `gevanni-cli` in your Python environment. Set the provider
credentials in the server's environment, for example `GEMINI_API_KEY` for Gemini.

```bash
python -m pip install 'gevanni[server]' gevanni-cli
gevanni serve --root ./workspace
```

In a second terminal with the same Python environment active, set the server
URL and list providers.

```bash
export GEVANNI_SERVER_URL=http://127.0.0.1:8716
gev providers
```

If the user already has a gevanni-webui backend, use its API URL. Pass
`--server URL` to select an endpoint for one command.

### Job history and recovery

Job IDs from the standard server expire when its process stops. Artifact URLs
remain valid for 24 hours after the server finishes writing the files. Durable
job history requires a gevanni-webui backend. On the standard server, `delete`
reports that there is no history record to delete. After a restart, `retry` can
recover results from a saved `job.json` containing the provider reference, or
from the provider reference itself, while the provider can still return them.

## Choose a model

`PROVIDER` in these examples means a provider name listed by `gev providers`.

```bash
gev PROVIDER models
gev PROVIDER schema MODEL
```

Use the model's app ID for `MODEL`. The schema shows its input and parameter
fields. Image generation and editing can use different app IDs. Use the
provider's editing app ID when it has one and you are supplying source images.

For Nano Banana 3, choose the app ID for your provider and task.

| Provider | Generate from a prompt | Edit a source image |
| --- | --- | --- |
| `gemini` or `vertex-ai` | `gemini-nano-banana-3` | `gemini-nano-banana-3` with `images` |
| `fal` | `google/nano-banana-3` | `google/nano-banana-3/edit` with `image_urls` |

Use the provider's schema to check output options. Gemini and Vertex AI use
`image_size` for 8K and `background: "transparent"` for a PNG with an alpha
channel. Fal uses `resolution` for 8K and `output_format: "png"` with
`background: "transparent"`.

## Validate, submit, and retrieve

Use [jobs.md](jobs.md) to write `job.json`. For a Gemini image, start with the
[bundled example](../examples/image.json).

```bash
gev gemini validate -c job.json
gev gemini run -c job.json --out ./generated
```

Use the chosen provider in place of `gemini`. Validation does not call a provider
or need its credentials. Run submits a new job and waits for processing. It prints
the service acceptance ID to stderr and JSON task results to stdout. Save both,
including the job ID. Each new run creates a new job even with identical JSON.
CLI options can override job values:

```bash
gev gemini run -c job.json --iterations 2 --max-concurrency 4
```

Ctrl-C stops the CLI's waiting without cancelling the job. Use its service job ID
(not the provider request ID) to inspect or operate on the same job:

```bash
gev gemini fetch --job-id JOB_ID
gev gemini cancel --job-id JOB_ID
gev gemini retry --job-id JOB_ID
```

Fetch retrieves current task states and stored artifact information. Tasks may
still be in progress. Cancel preserves confirmed artifacts and asks providers to
cancel accepted unfinished tasks when supported. Retry checks accepted
generations and saves artifacts from completed or incomplete results. Recover
one task with `--task NUMBER` or recover all unsaved tasks that have typed
references. Retry can also use a local job record or a typed provider reference
on its own. See
[recovery.md](recovery.md) for the three input forms.

## Save generated files

`run` and `export` save generated files and `job.json` on the machine running
`gev`. Use `--out` to choose an output directory. Each job gets its own directory
named after the ID returned by the backend. If you need one artifact, get its
task and artifact numbers from the job and consult `gev PROVIDER download --help`.

An `incomplete` task can have artifacts if the provider returned output before
stopping. A `failed` job can contain those artifacts. Check the task states and
which files were saved before reporting the result. An external-output receipt
records delivery by the provider.
[recovery.md](recovery.md) covers incomplete jobs and interrupted operations.
