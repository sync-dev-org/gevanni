# Recover from failures

- **Cannot connect:** start `gev serve`, keep it running, and match its URL with
  `GEVANNI_SERVER_URL` or the provider operation's `--server`. The default is
  `http://127.0.0.1:8716`. `gev serve --help` explains root, port, and store options.
- **Missing service extra:** install `gevanni[server]` in the environment running
  the service. The CLI can connect to a service from an installation without this
  extra.
- **Root cannot be written:** omit `--root` to use `~/.gevanni`, or select a writable
  directory. Existing roots in an unsupported record format need a new root; keep
  existing data intact.
- **Missing credentials or authentication failure:** inspect `gev PROVIDER --help`,
  configure that provider in the service's environment, and restart the service.
  On Windows, reopen the terminal after changing user environment variables.
  Do not print credentials to diagnose the problem.
- **Corporate TLS failure:** provider connections use the OS certificate store.
  Ask the administrator to install the corporate root certificate. For uv
  installation, the CLI help documents
  `uv --system-certs tool install 'gevanni[server,media]'`.
- **Invalid app ID, parameter, or input:** use `gev PROVIDER models` and the
  service's model schema, fix the job, and run `gev PROVIDER validate -c job.json`.
  Local paths must stay under the service root. Check the field's supported input
  type and MIME. YAML job files are not supported.
- **CLI interrupted or response lost:** retain the service acceptance ID and run
  `gev PROVIDER fetch --job-id JOB_ID`. Do not submit another run just to check an
  existing job. A new run creates a separate generation and may duplicate charges.
- **Incomplete or failed tasks:** inspect each fetched task's provider state and
  storage/record failure. Provider completion alone does not prove the artifact
  was saved. Use `gev PROVIDER retry --job-id JOB_ID` to finish an existing job
  when appropriate; it keeps completed tasks but can submit new provider work.
  Report partial success if some tasks remain incomplete.
- **Cancellation unsupported:** `gev PROVIDER cancel --job-id JOB_ID` reports the
  provider's confirmed states; inspect them with fetch rather than claiming that
  all provider work stopped.
- **Download/export failed:** use an existing local parent and a new filename for
  `gev PROVIDER download --job-id JOB_ID --task 1 --artifact 1 --output result.png`.
  `gev PROVIDER export --job-id JOB_ID --directory exports` writes on the service
  host under its root. Check the artifact's actual MIME and use a suitable suffix.
  External-output receipts do not contain local artifact files.

For an unfamiliar failure, read the selected operation's help and preserve the
job ID and non-secret error details in the report. Stop repeating a failing
submission when its cause is unresolved; ask for the specific missing setting
or input needed to continue.
