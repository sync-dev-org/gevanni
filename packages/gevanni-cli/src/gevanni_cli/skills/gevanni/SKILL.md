---
name: gevanni
description: Generate or process images, video, speech, music, and other media with gevanni's gev CLI. Use when the user asks to use gevanni, submit a generation job, retrieve its artifacts, or recover an interrupted job.
---

# Use gevanni

Use the installed `gev` CLI to carry out the user's media request. Read
[references/workflow.md](references/workflow.md) to connect to a standard
gevanni server or a gevanni-webui backend, choose a model, submit jobs, and
save generated files. Read [references/jobs.md](references/jobs.md)
when writing a job, and [references/recovery.md](references/recovery.md) when an
operation fails or waiting is interrupted. A minimal image job is in
[examples/image.json](examples/image.json).

Choose an installed model that fits the requested output and inputs. Check its
parameter schema rather than inventing fields. Keep the service job ID from the
submission and any typed provider references. Use `fetch` to check the job
state and `retry` to recover accepted results. Report the confirmed task
states and downloaded file paths, including any incomplete tasks.

For Higgsfield images and video, use `gev higgs models` to list endpoint IDs and
`gev higgs schema MODEL` to check the fields for the selected endpoint. Supply a
public URL or a local file in a media URL field, then use
`gev higgs validate -c job.json` and `gev higgs run -c job.json`. The backend uses its `HF_KEY` to call
Higgsfield and uploads local media when the job runs.

For Runway images, video, audio, 3D meshes, and recipes, use `gev runway models`
and `gev runway schema MODEL` to choose the exact endpoint and model ID or recipe
ID. Set that ID as `app_id`. Use `gev runway validate -c job.json` and
`gev runway run -c job.json`. The backend uses `RUNWAYML_API_SECRET` and uploads
local media to Runway when the job runs.

Keep secrets out of job files, command arguments, and reports. Help works offline.
Model discovery, validation, and generation use the configured server. Check
`gev --help` and operation help before using unfamiliar options.
