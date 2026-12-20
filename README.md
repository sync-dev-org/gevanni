# gevanni

gevanni calls image, video, speech, music, and other generation APIs from JSON
jobs. It has three parts:

- `gevanni.core`: a Python library that calls a provider API for one generation.
- `gevanni.server`: components that expand a job into tasks and run them, and the
  standard REST and SSE service `gevanni serve` with an expiring artifact cache.
- `gev`, in the separate `gevanni-cli` package: a CLI and Python client for the
  REST API. It includes a Claude Code skill.

- Introduction: https://sync-dev-org.github.io/gevanni/
- Documentation (in Japanese): https://sync-dev-org.github.io/gevanni/guide/
- Repository: https://github.com/sync-dev-org/gevanni

Requires Python 3.12 or later.

## Installation

Install the standard server and the CLI in one Python environment:

```bash
python -m pip install 'gevanni[server]' gevanni-cli
```

Install `gevanni[server,media]` instead to embed generation records in images,
process Topaz videos, or use the image helpers. Without the `media` extra, the
server stores images unchanged and `gev` prints a warning such as
`Task 1: Skipped image metadata: install gevanni[media]`.

[Installation](https://sync-dev-org.github.io/gevanni/guide/install.html)
covers uv, wheels from GitHub Releases, and upgrades.

## Quick start

In the first terminal, put a Gemini API key in the server's environment and
start the server:

```bash
export GEMINI_API_KEY='<your-api-key>'
gevanni serve
```

In a second terminal with the same Python environment, point `gev` at the
server and list the models:

```bash
export GEVANNI_SERVER_URL=http://127.0.0.1:8716
gev gemini models
```

Save this job as `job.json`:

```json
{
  "app_id": "gemini-nano-banana-2.1",
  "parameters": {"prompt": "A friendly robot in a sunlit workshop"}
}
```

Validate the job, then run it:

```bash
gev gemini validate -c job.json
gev gemini run -c job.json --out ./generated
```

`run` waits for the job and saves the generated files and `job.json` under
`./generated/JOB_ID/`. See
[First generation](https://sync-dev-org.github.io/gevanni/guide/first-generation.html).

## Providers and models

`gev` has one subcommand for each provider API. Every subcommand uses the same
job format and the same common operations.

| Subcommand | Calls | Generates |
|---|---|---|
| `gev gemini` | Gemini API | Images, video, speech, and music |
| `gev vertex-ai` | Google Cloud Agent Platform (formerly Vertex AI) | Images, video, speech, and music |
| `gev openai` | OpenAI API | Text responses, images, transcriptions, and Decisions API answers |
| `gev fal` | fal.ai queue API | Images, video, audio, music, 3D models, and more |
| `gev topaz` | Topaz Labs API | Enhanced and processed images and videos |
| `gev litellm` | A LiteLLM proxy | Gemini and GPT Image images, and Omni video |
| `gev higgs` | Higgsfield API | Images and video |
| `gev runway` | Runway API | Images, video, audio, 3D meshes, and recipes |

Google's Nano Banana 3 image model is `gemini-nano-banana-3` in `gev gemini`,
`gev vertex-ai`, and `gev litellm`, with `gemini-nano-banana-3/edit` for
editing through `gev litellm`. In each of these subcommands, it has the same
fields as Nano Banana 2.1 and also accepts `8K` in `image_size`. In `gev gemini`
and `gev vertex-ai`, it also takes `background` (`auto`, `transparent` or
`opaque`); `background: "transparent"` returns a PNG with an alpha channel.
In `gev fal`, it is
`google/nano-banana-3` and `google/nano-banana-3/edit`: `resolution` also
accepts `8K`, and the models add `background`, `enable_image_search`, and, for
editing, `mask_url`.

Run `gev PROVIDER models` and `gev PROVIDER schema MODEL` to list the models and
fields that the server offers. See
[Providers](https://sync-dev-org.github.io/gevanni/guide/providers.html).

## Claude Code skill

`gevanni-cli` includes the `gevanni` skill for Claude Code. On macOS and Linux,
run this command after installing `gevanni-cli` and again after each update:

```bash
gev skill install
```

`gev skill uninstall` removes the skill. See
[Claude Code skill](https://sync-dev-org.github.io/gevanni/guide/claude-code.html).

## Job history and recovery

The standard server keeps jobs in its process, so its job IDs expire when the
process stops. Artifact URLs remain valid for 24 hours after the server writes
the files. After a restart, `gev PROVIDER retry` recovers results that the
provider accepted, from a saved `job.json` or a provider reference. Durable job
history requires a gevanni-webui backend; set `GEVANNI_SERVER_URL` to its API URL.
See [Recovery](https://sync-dev-org.github.io/gevanni/guide/recovery.html).

## Documentation

| Topic | Page |
|---|---|
| Install, first generation | [install](https://sync-dev-org.github.io/gevanni/guide/install.html), [first generation](https://sync-dev-org.github.io/gevanni/guide/first-generation.html) |
| Jobs: iterations, matrices, input files | [jobs](https://sync-dev-org.github.io/gevanni/guide/jobs.html) |
| Status, export, exit codes, output layout | [results](https://sync-dev-org.github.io/gevanni/guide/results.html) |
| Recovery after an interruption | [recovery](https://sync-dev-org.github.io/gevanni/guide/recovery.html) |
| Providers, credentials, and endpoints | [providers](https://sync-dev-org.github.io/gevanni/guide/providers.html), [Gemini API](https://sync-dev-org.github.io/gevanni/guide/gemini.html), [Agent Platform](https://sync-dev-org.github.io/gevanni/guide/vertex-ai.html), [OpenAI](https://sync-dev-org.github.io/gevanni/guide/openai.html), [fal.ai](https://sync-dev-org.github.io/gevanni/guide/fal.html), [Topaz](https://sync-dev-org.github.io/gevanni/guide/topaz.html), [LiteLLM](https://sync-dev-org.github.io/gevanni/guide/litellm.html), [Higgsfield](https://sync-dev-org.github.io/gevanni/guide/higgs.html), [Runway](https://sync-dev-org.github.io/gevanni/guide/runway.html) |
| `gevanni.core`, `gevanni.server`, `gevanni.helper`, `gevanni_cli.Client` | [Python](https://sync-dev-org.github.io/gevanni/guide/python.html) |
| REST API and SSE | [REST API](https://sync-dev-org.github.io/gevanni/guide/rest-api.html) |
| Access from another machine on a tailnet | [remote](https://sync-dev-org.github.io/gevanni/guide/remote.html) |
| Every command, option, and environment variable | [reference](https://sync-dev-org.github.io/gevanni/guide/reference.html) |

## License

gevanni is distributed under the [MIT License](LICENSE).
