# Recover from failures

- **Cannot connect:** confirm the URL of the [configured server](workflow.md#connect-to-a-server).
  Set `GEVANNI_SERVER_URL` or pass `--server URL` on the operation.
- **Provider authentication failure:** check the provider credentials on the
  server performing generation.
- **Invalid app ID, parameter, or input:** inspect `gev PROVIDER models` and the
  model schema. Fix the job and run `gev PROVIDER validate -c job.json`.
- **CLI interrupted or response lost:** retain the service job ID and any typed
  provider references you received. Run `gev PROVIDER fetch --job-id JOB_ID` for
  the current task states and artifact URLs. Use `retry` for accepted results
  that still need to be recovered. A new `run` creates a separate generation.
- **Cancellation unsupported:** `gev PROVIDER cancel --job-id JOB_ID` reports
  the provider's confirmed states. Check them with `fetch`.
- **Download or export failed:** confirm the output directory is writable.
  Use `gev PROVIDER download --help` to download a single known artifact.

## Recover accepted results

Use a saved record containing the provider reference, the service job ID while
the server still knows the job, or the typed provider reference on its own.

```sh
gev fal retry --job-record generated/JOB_ID/job.json
gev fal retry --job-id JOB_ID --task 2 --out generated
gev fal retry --reference '{"request_id":"REQUEST_ID","model":"fal-ai/MODEL"}'
```

Copy the reference's `request_id` and required provider fields, such as the fal
model, from the original job state or generation record. Use `--task NUMBER`
with a job record or job ID to recover just that task. Omit it to recover the
tasks with typed references whose artifacts have yet to be saved.

Recovery checks the provider for the existing result. It never starts a
generation. For a job, it keeps existing files and records and adds the newly
saved filenames and their SHA-256 hashes to the original task in `job.json`.
A direct reference writes artifacts and the provider's result information in
`result.json` under `request-<SHA-256 of the UTF-8 request_id>/`. Check the task
states and saved paths when reporting partial results.

When a reference is incomplete, report the missing fields. The provider may
already have accepted the job. Only suggest sending the complete job again if
the record confirms the provider did not accept it: the task is `not_submitted`,
or its `error` has `generation_not_accepted` set to `true`.
