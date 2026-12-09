# Service, models, and generation

## Start or select the service

Check `gev --version` and `gev --help`. The default service URL is
`http://127.0.0.1:8716`. A running Playground at that address also serves the CLI.
To start a local service, run the following in a terminal that can stay open:

```bash
gev serve --open
```

The default root is `~/.gevanni`. To choose another writable root or store, use
`gev serve --root ./workspace --store-dir /data/media-store`. Relative input paths
and export directories are relative to the service root, not the job JSON file.
Keep the service running while jobs execute. Stopping it can leave provider work
running; recorded jobs recover on restart. When using another service, set
`GEVANNI_SERVER_URL`, or put `--server` after a provider operation, for example
`gev gemini fetch --job-id JOB_ID --server http://127.0.0.1:8716`.

Credentials belong in the environment of the process starting the service.
Read `gev PROVIDER --help` for the selected provider's setup. The API-key
variables are `GEMINI_API_KEY`, `FAL_KEY`, `TOPAZ_API_KEY`, `OPENAI_API_KEY`, and
`LITELLM_API_KEY`. LiteLLM also needs `LITELLM_BASE_URL`. `vertex-ai` uses Google
ADC and `GOOGLE_CLOUD_PROJECT`. Let the user supply credentials through their
existing secret-management workflow; do not put secret values into shell commands.
On Windows, open a new terminal after changing user environment variables and
start the service from there.

## Choose a model

`PROVIDER` in these examples means a registered subcommand such as `gemini`,
`vertex-ai`, `fal`, `topaz`, `openai`, or `litellm`.

```bash
gev PROVIDER models
```

The list is local to the installed CLI and needs no credentials or service.
The Playground Models screen at `/models` on the service shows model inputs and
parameter fields and exports ready-to-use job JSON. The REST API provides the
service's model list at `GET /api/providers/PROVIDER/models` and the selected
model's parameter schema at
`GET /api/providers/PROVIDER/schema?model=APP_ID`. URL-encode the `model` query
value, especially model IDs containing `/`. Use the running service's schema when
its version differs from the CLI. Image generation and editing can use different
app IDs; select an editing model when supplying source images.

## Validate, submit, and retrieve

Write a job using [jobs.md](jobs.md), then validate it through the service:

```bash
gev gemini validate -c job.json
gev gemini run -c job.json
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
still be in progress. Cancel preserves completed results and asks providers to
cancel accepted unfinished tasks when supported. Retry waits for unfinished tasks,
keeps completed tasks and resolved parameters/seeds, and clears a cancellation
request. It can submit new provider work and incur charges; use it when completing
the existing job is the user's intent.

## Save generated files

Read the task and artifact numbers from the fetched job. Both start at 1. Download
one saved artifact to a new file on the CLI machine, using an existing parent
directory:

```bash
gev gemini download --job-id JOB_ID --task 1 --artifact 1 --output result.png
```

Existing files are preserved. To export all stored artifacts on the service host:

```bash
gev gemini export --job-id JOB_ID --directory exports
```

`exports` is under the service root. An external-output receipt is a record of the
provider's delivery, not a downloadable local artifact. Check each task's state
and actual output before reporting success. See [recovery.md](recovery.md) for
partial failures and interrupted operations.
