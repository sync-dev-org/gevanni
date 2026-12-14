# Service, models, and generation

## Select the backend

Check `gev --version` and `gev --help`. Set `GEVANNI_SERVER_URL` to the
gevanni-webui backend URL provided for the installation. Use a command's
`--server` option when you need to select a specific backend for that invocation.
The server performing generation holds the provider credentials.

## Choose a model

`PROVIDER` in these examples means a provider name listed by `gev providers`.

```bash
gev PROVIDER models
```

The command shows the models returned by the configured backend. The WebUI
Models page shows input and parameter fields for the selected model and can export
job JSON. Image generation and editing can use different app IDs. Select an
editing model when supplying source images.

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
cancel accepted unfinished tasks when supported. Retry checks accepted
generations and saves completed results. Recover one task with `--task NUMBER`
or recover all unsaved tasks that have typed references. Retry can also use a
local job record or a typed provider reference on its own. See
[recovery.md](recovery.md) for the three input forms.

## Save generated files

`run` and `export` save generated files and `job.json` on the machine running
`gev`. Use `--out` to choose an output directory. Each job gets its own directory
named after the ID returned by the backend. If you need one artifact, get its
task and artifact numbers from the job and consult `gev PROVIDER download --help`.

Check the task states and confirm which files were saved before reporting the
result. An external-output receipt records delivery by the provider.
[recovery.md](recovery.md) covers incomplete jobs and interrupted operations.
