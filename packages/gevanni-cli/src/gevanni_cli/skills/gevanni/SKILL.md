---
name: gevanni
description: Generate or process images, video, speech, music, and other media with gevanni's gev CLI. Use when the user asks to use gevanni, submit a generation job, retrieve its artifacts, or recover an interrupted job.
---

# Use gevanni

Use the installed `gev` CLI to carry out the user's media request. Read
[references/workflow.md](references/workflow.md) for connection setup, model discovery,
job submission, and artifact retrieval. Read [references/jobs.md](references/jobs.md)
when writing a job, and [references/recovery.md](references/recovery.md) when an
operation fails or waiting is interrupted. A minimal image job is in
[examples/image.json](examples/image.json).

Choose an installed model that fits the requested output and inputs. Check its
parameter schema rather than inventing fields. Keep the service job ID from the
submission and any typed provider references. Use `fetch` to check the job
state and `retry` to recover accepted results. Report the confirmed task
states and downloaded file paths, including any incomplete tasks.

Keep secrets out of job files, command arguments, and reports. Help works offline.
Model discovery, validation, and generation use the configured backend. Use `gev --help` and operation help to check
the installed version's commands before acting on unfamiliar options.
