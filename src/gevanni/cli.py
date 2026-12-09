"""Provider subcommands implemented by the REST service's HTTP client."""

from importlib.metadata import version
from pathlib import Path
from typing import Annotated

import typer

from gevanni._service_cli import DEFAULT_SERVER
from gevanni._service_cli import command as service_command
from gevanni._skill_cli import install_skill, uninstall_skill
from gevanni.core import Provider, ProviderRegistry, default_registry

ConfigPath = Annotated[
    Path,
    typer.Option(
        "--config",
        "-c",
        exists=True,
        dir_okay=False,
        readable=True,
        help="Local JSON job file with app_id and parameters. "
        "Input paths are relative to the service root.",
    ),
]
JobId = Annotated[
    str,
    typer.Option(
        "--job-id",
        help="Service job acceptance ID printed by run; distinct from the provider's request_id.",
    ),
]
Server = Annotated[
    str | None,
    typer.Option(
        "--server",
        help=f"REST service URL. Overrides GEVANNI_SERVER_URL; default: {DEFAULT_SERVER}.",
    ),
]

APP_HELP = (
    "Generate media with provider APIs through the gevanni REST service.\n\n"
    "Start `gev serve`, then submit a JSON job from another terminal. The service reads "
    "provider credentials, runs tasks, and saves artifacts. The CLI is a REST client; "
    "help, --version, provider `models`, and `skill` work offline without a running service.\n\n"
    "Examples:\n"
    "  gev serve --open\n"
    "  gev gemini models\n"
    "  gev gemini validate -c job.json\n"
    "  gev gemini run -c job.json\n"
    "  gev gemini fetch --job-id JOB_ID\n\n"
    "JSON jobs:\n"
    "  Minimal Gemini image job (save as job.json):\n"
    '  {"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "A robot"}}\n\n'
    "  Optional iterations and a Cartesian matrix (four tasks):\n"
    "  {\n"
    '    "app_id": "gemini-nano-banana-2.1",\n'
    '    "parameters": {"prompt": "Day"},\n'
    '    "iterations": 2,\n'
    '    "matrix_axes": {"mode": "cartesian", "axes": [\n'
    '      {"field": "prompt", "values": ["Day", "Night"]}\n'
    "    ]}\n"
    "  }\n\n"
    "  The parameters object depends on the chosen model. Omit iterations for 1 task per "
    "combination; max_concurrency defaults to 8 per job. Input paths are relative to "
    "the service root, not the JSON file. Use `gev PROVIDER models` for registered "
    "app_id values and the Playground Models page for parameter fields and exporting "
    "a ready-to-use JSON job.\n\n"
    "Troubleshooting:\n"
    "  Cannot connect: start `gev serve`; match --server or GEVANNI_SERVER_URL to its "
    f"address (default {DEFAULT_SERVER}). Put --server after the provider operation.\n"
    "  Missing credentials: see `gev PROVIDER --help`; set its environment variables "
    "in the process starting the service, then restart the service. On Windows, open "
    "a new terminal after changing user environment variables, then start `gev serve` there.\n"
    "  Corporate proxy TLS certificate errors: gevanni's provider connections use the "
    "OS certificate store. Ask your administrator to install the corporate root certificate. "
    "For uv installation, use `uv --system-certs tool install 'gevanni[server,media]'`.\n"
    "  Cannot write the root: omit --root to use ~/.gevanni, or choose a writable directory.\n\n"
    "Related:\n"
    "  gev serve --help         Service root, port, store, and browser options.\n"
    "  gev skill --help         Install or remove the Claude Code skill.\n"
    "  gev PROVIDER --help      Provider authentication and model-selection tips.\n"
    "  gev PROVIDER run --help  Submission, overrides, and interrupted jobs.\n"
    "  Open http://127.0.0.1:8716/models on a running service to explore models.\n"
)

_PROVIDER_GUIDES = {
    "gemini": (
        "Google Gemini API (Interactions).",
        "Set GEMINI_API_KEY in the service environment. Optionally override the endpoint "
        "with GOOGLE_GEMINI_BASE_URL. Image models can accept reference images in images.",
    ),
    "vertex-ai": (
        "Google Cloud Agent Platform (formerly Vertex AI).",
        "Use Google ADC (Application Default Credentials): "
        "gcloud auth application-default login. Set GOOGLE_CLOUD_PROJECT in the service "
        "environment; GOOGLE_CLOUD_LOCATION defaults to global. "
        "Optionally override the endpoint with GOOGLE_VERTEX_BASE_URL.",
    ),
    "fal": (
        "fal.ai queue API for generation and processing.",
        "Set FAL_KEY in the service environment. Optional endpoint overrides: "
        "FAL_QUEUE_RUN_HOST and FAL_RUN_HOST. Use upload for local files when a model "
        "needs a CDN URL. Choose text-to-image/text-to-video for generation and the "
        "appropriate /edit or image-to-video model for source media.",
    ),
    "topaz": (
        "Topaz Labs image and video processing APIs.",
        "Set TOPAZ_API_KEY in the service environment. Optionally override the endpoint "
        "with TOPAZ_BASE_URL. Choose a registered video app_id ending in /express for "
        "express processing; use the regular app_id for the normal upload workflow. "
        "Use estimate for image and non-express video jobs; express costs are reported "
        "after submission. Inspect credits for the account balance.",
    ),
    "openai": (
        "OpenAI Responses, Images, and audio transcription APIs.",
        "Set OPENAI_API_KEY in the service environment. Optionally override the endpoint "
        "with OPENAI_BASE_URL. For image generation, use the base app_id without source "
        "images. For editing, choose its /edit app_id and supply image (local files) "
        "or images (URLs), exactly one of these fields.",
    ),
    "litellm": (
        "LiteLLM proxy Images and Interactions APIs.",
        "Set both LITELLM_API_KEY and LITELLM_BASE_URL in the service environment; "
        "there is no default proxy endpoint. Image generation uses the base app_id. "
        "Editing uses its /edit app_id and requires source images: image for local "
        "files, or images for URL inputs on GPT Image models. Choose exactly one "
        "source field. Generation models do not accept editing inputs.",
    ),
}


def _help(summary: str, examples: str, related: str, *, tips: str = "") -> str:
    return (
        f"{summary}\n\n"
        + (f"{tips}\n\n" if tips else "")
        + f"Examples:\n{examples}\n\nRelated:\n{related}"
    ).replace("[", r"\[")


def _show_version(value: bool) -> None:
    if value:
        typer.echo(f"gevanni {version('gevanni')}")
        raise typer.Exit()


def _provider_app(provider_type: type[Provider]) -> typer.Typer:
    name = provider_type.name
    prefix = f"gev {name}"
    description, setup = _PROVIDER_GUIDES.get(
        name,
        (f"{name} provider API.", "Configure provider authentication in the service environment."),
    )
    commands = typer.Typer(
        no_args_is_help=True,
        short_help=description,
        help=_help(
            f"{description} Operations are REST clients of a running gevanni service.",
            f"  {prefix} models\n  {prefix} validate -c job.json\n  {prefix} run -c job.json",
            f"  {prefix} models         List registered app_id values offline.\n"
            f"  {prefix} run --help     Job submission and overrides.\n"
            "  gev --help             JSON examples and troubleshooting.\n"
            "  gev serve --help       Start the service with provider credentials.",
            tips=f"Service environment:\n  {setup}\n\n"
            "Tips:\n  Set credentials before starting the service. After changing Windows user "
            "environment variables, open a new terminal and restart the service. "
            "The CLI does not read provider credentials.\n"
            f"  Run `{prefix} models` for the installed model list. The Playground Models "
            "page shows parameter fields and exports JSON jobs.\n"
            "  If the service cannot be reached, start `gev serve` and match --server or "
            f"GEVANNI_SERVER_URL (default {DEFAULT_SERVER}).",
        ),
    )

    @commands.command(
        help=_help(
            "List registered model app_id values offline, without credentials or a running "
            "service.",
            f"  {prefix} models",
            f"  {prefix} --help        Authentication and model-selection tips.\n"
            f"  {prefix} run --help    Submit a JSON job using an app_id from this list.",
            tips="The list comes from this installed version. Use the Playground Models page "
            "on a running service to inspect its models and parameter fields.",
        )
    )
    def models() -> None:
        typer.echo("\n".join(sorted(provider_type.models)))

    @commands.command(
        help=_help(
            "Submit a JSON job to the REST service, wait for processing, "
            "and print JSON task results.",
            f"  {prefix} run -c job.json\n"
            f"  {prefix} run -c job.json --iterations 2 --max-concurrency 4\n"
            f"  {prefix} run -c job.json --server {DEFAULT_SERVER}",
            f"  {prefix} models      List model app_id values offline.\n"
            f"  {prefix} validate    Check the job before submitting.\n"
            f"  {prefix} fetch       Retrieve a job by its service acceptance ID.\n"
            f"  {prefix} cancel      Explicitly cancel a job.\n"
            f"  {prefix} retry       Retry unfinished tasks.\n"
            "  gev --help           JSON examples, authentication, and connection troubleshooting.",
            tips="The JSON job has app_id and parameters; optional iterations defaults to 1, "
            "max_concurrency to 8. matrix_axes expands parameter combinations. CLI options "
            "override the job's values. Input paths resolve under the service root; artifacts "
            "stay in the service store until export or download.\n"
            "The acceptance ID is printed to stderr; final JSON goes to stdout. Ctrl-C stops "
            "waiting without cancelling the job. Use fetch to check it, cancel to stop it, "
            "or retry to finish unfinished tasks; another run creates a new job.",
        )
    )
    def run(
        config: ConfigPath,
        iterations: Annotated[
            int | None,
            typer.Option(
                "--iterations",
                "-n",
                min=1,
                help="Repeat each parameter combination N times. "
                "Overrides JSON iterations; default: JSON value or 1.",
            ),
        ] = None,
        max_concurrency: Annotated[
            int | None,
            typer.Option(
                "--max-concurrency",
                min=1,
                help="Maximum simultaneous tasks for this job. Overrides JSON max_concurrency; "
                "default: JSON value or 8, within the service limit.",
            ),
        ] = None,
        server: Server = None,
    ) -> None:
        """Submit a job to the service and wait for its saved results."""
        service_command(
            provider_type.name,
            "run",
            server=server,
            config=config,
            iterations=iterations,
            max_concurrency=max_concurrency,
        )

    @commands.command(
        help=_help(
            "Retrieve a service job's current task states and stored artifact information as JSON.",
            f"  {prefix} fetch --job-id JOB_ID",
            f"  {prefix} download --help    Save an artifact locally.\n"
            f"  {prefix} retry --help       Retry unfinished tasks.",
            tips="Use the service acceptance ID, not the provider request_id. Fetch can retrieve "
            "provider progress and save completed artifacts in the service store; it does not "
            "create a new generation. Incomplete tasks may still be in progress.",
        )
    )
    def fetch(job_id: JobId, server: Server = None) -> None:
        """Retrieve a service job using its acceptance ID."""
        service_command(provider_type.name, "fetch", server=server, job_id=job_id)

    @commands.command(
        help=_help(
            "Ask the service to cancel unfinished tasks and print their confirmed states as JSON.",
            f"  {prefix} cancel --job-id JOB_ID",
            f"  {prefix} fetch --help    Inspect task states.\n"
            f"  {prefix} retry --help    Explicitly resume unfinished tasks.",
            tips="Unsubmitted tasks are stopped; accepted tasks use provider cancellation when "
            "available. Already completed results are preserved. Cancellation support depends "
            "on the provider; check each task's reported state.",
        )
    )
    def cancel(job_id: JobId, server: Server = None) -> None:
        """Cancel a service job using its acceptance ID."""
        service_command(provider_type.name, "cancel", server=server, job_id=job_id)

    @commands.command(
        help=_help(
            "Retry unfinished tasks of an existing service job and wait for JSON results.",
            f"  {prefix} retry --job-id JOB_ID",
            f"  {prefix} fetch --help    Check the existing job.\n"
            f"  {prefix} run --help      Submit a new job instead.",
            tips="Completed tasks are kept. Resolved parameters and seeds are reused; provider "
            "progress is fetched when possible. New submissions may incur provider charges. "
            "Retry also clears the job's cancellation request.",
        )
    )
    def retry(job_id: JobId, server: Server = None) -> None:
        """Retry unfinished tasks of an existing service job."""
        service_command(provider_type.name, "retry", server=server, job_id=job_id)

    @commands.command(
        help=_help(
            "Delete one job from the service's history and print its job ID.",
            f"  {prefix} delete --job-id JOB_ID\n"
            f"  {prefix} delete --job-id JOB_ID --server {DEFAULT_SERVER}",
            f"  {prefix} cancel --help    Cancel unfinished tasks before deleting.\n"
            f"  {prefix} fetch --help     Check whether processing has finished.",
            tips="Deletion removes job, task, and artifact records. Files in the service "
            "store are preserved. Use the service acceptance ID, not the provider request_id.\n"
            "If the service is processing the job, cancel it first or wait for processing "
            "to finish, then delete it. If the job is not found, check the job ID and --server.",
        )
    )
    def delete(job_id: JobId, server: Server = None) -> None:
        """Delete one service job using its acceptance ID."""
        service_command(provider_type.name, "delete", server=server, job_id=job_id)

    @commands.command(
        help=_help(
            "Copy a job's stored artifacts to a directory on the service host "
            "and print JSON paths.",
            f"  {prefix} export --job-id JOB_ID --directory exports",
            f"  {prefix} download --help    Download one artifact to this machine.",
            tips="--directory is relative to the server root, not the CLI's current directory. "
            "The destination must stay within the service root. External-output receipts "
            "are not exported as files.",
        )
    )
    def export(
        job_id: JobId,
        directory: Annotated[
            str,
            typer.Option(
                "--directory", help="Directory relative to the service root, on the server"
            ),
        ],
        server: Server = None,
    ) -> None:
        """Copy a job's stored artifacts to a directory on the service host."""
        service_command(
            provider_type.name, "export", server=server, job_id=job_id, directory=directory
        )

    @commands.command(
        help=_help(
            "Download one saved task artifact from the service to a new local file.",
            f"  {prefix} download --job-id JOB_ID --task 1 --artifact 1 --output result.png",
            f"  {prefix} fetch --help     Find task numbers and artifact numbers.\n"
            f"  {prefix} export --help    Copy all artifacts on the service host.",
            tips="Task and artifact numbers start at 1 within their job and task. The output "
            "path is on the CLI machine. Choose an existing parent directory and a new "
            "filename; existing files are not overwritten. The saved local path is printed.",
        )
    )
    def download(
        job_id: JobId,
        task: Annotated[
            int, typer.Option("--task", min=1, help="Task number within the job (starts at 1).")
        ],
        artifact: Annotated[
            int,
            typer.Option(
                "--artifact", min=1, help="Artifact number within the task (starts at 1)."
            ),
        ],
        output: Annotated[
            Path,
            typer.Option(
                "--output",
                dir_okay=False,
                help="New local output file; parent directory must exist. "
                "Existing files are preserved.",
            ),
        ],
        server: Server = None,
    ) -> None:
        """Download one task artifact to a new local file."""
        service_command(
            provider_type.name,
            "download",
            server=server,
            job_id=job_id,
            destination=output,
            task_number=task,
            artifact_number=artifact,
        )

    @commands.command(
        help=_help(
            "Validate a JSON job through the service without provider credentials or API calls.",
            f"  {prefix} validate -c job.json",
            f"  {prefix} models      List registered app_id values offline.\n"
            f"  {prefix} run --help   Submit a validated job.\n"
            "  gev --help           JSON examples and service connection troubleshooting.",
            tips="A running service is required. Input paths are checked against its root and "
            "input store. Success prints valid and the app_id; invalid fields are reported "
            "without submitting a generation. YAML files are not supported.",
        )
    )
    def validate(config: ConfigPath, server: Server = None) -> None:
        """Validate the job using the service's root and input store."""
        service_command(provider_type.name, "validate", server=server, config=config)

    if provider_type.name == "fal":

        @commands.command(
            help=_help(
                "Upload local files to the fal CDN through the service; "
                "print successful path/URL pairs as TSV.",
                f"  {prefix} upload image.png clip.mp4",
                f"  {prefix} run --help    Use the returned CDN URLs in a job.",
                tips="FILES are paths on the CLI machine, sent via the service using its FAL_KEY. "
                "Each success prints local path, a tab, and CDN URL. A failed file is reported "
                "on stderr; other files are still attempted, and any failure exits nonzero.",
            )
        )
        def upload(
            files: Annotated[
                list[Path], typer.Argument(help="One or more local files to upload to the fal CDN.")
            ],
            server: Server = None,
        ) -> None:
            """Send local files to the service and print each successful path and CDN URL as TSV."""
            service_command(provider_type.name, "upload", server=server, files=files)

    elif provider_type.name == "topaz":

        @commands.command(
            help=_help(
                "Estimate image or non-express video processing cost through the service; "
                "print JSON.",
                f"  {prefix} estimate -c job.json",
                f"  {prefix} credits       Inspect the account balance.\n"
                f"  {prefix} run --help    Submit a processing job.",
                tips="Requires the service's TOPAZ_API_KEY. The estimate does not submit a "
                "generation. Express video models (/express) report estimates after submission "
                "and do not support this pre-submission estimate.",
            )
        )
        def estimate(config: ConfigPath, server: Server = None) -> None:
            """Estimate the cost of an image or non-express video job through the service."""
            service_command(provider_type.name, "estimate", server=server, config=config)

        @commands.command(
            help=_help(
                "Read the Topaz account credit balance through the service and print JSON.",
                f"  {prefix} credits",
                f"  {prefix} estimate --help    Estimate a job before submitting it.",
                tips="The service uses TOPAZ_API_KEY for the account. Set it before starting "
                "the service; no generation is submitted.",
            )
        )
        def credits(server: Server = None) -> None:
            """Return the account's credit balance through the service."""
            service_command(provider_type.name, "credits", server=server)

    return commands


def create_app(
    *,
    registry: ProviderRegistry | None = None,
) -> typer.Typer:
    app = typer.Typer(
        help=APP_HELP.replace("[", r"\["),
        no_args_is_help=True,
        pretty_exceptions_enable=False,
    )

    @app.callback()
    def main(
        show_version: Annotated[
            bool,
            typer.Option(
                "--version",
                callback=_show_version,
                is_eager=True,
                help="Show the installed gevanni version and exit (offline).",
            ),
        ] = False,
    ) -> None:
        pass

    skill_location = (
        "Destination: <CLAUDE_CONFIG_DIR>/skills/gevanni when CLAUDE_CONFIG_DIR is set; "
        "otherwise ~/.claude/skills/gevanni. These commands work offline without a service "
        "or provider credentials."
    )
    skill_recovery = (
        "Troubleshooting:\n"
        "  An existing gevanni directory without the .gevanni-skill marker file is preserved. "
        "Back it up and move it yourself, or select another Claude Code configuration using "
        "CLAUDE_CONFIG_DIR. Links are also preserved. For file permission errors, check that "
        "you can write the configuration directory and retry."
    )
    skill_examples = "  gev skill install\n  gev skill uninstall"
    skill_related = (
        "  gev skill install --help    Install or refresh the bundled skill.\n"
        "  gev skill uninstall --help  Remove a skill installed by gevanni.\n"
        "  gev --help                  Generation workflow and provider commands."
    )
    skill = typer.Typer(
        no_args_is_help=True,
        help=_help(
            "Install or remove the bundled gevanni skill for Claude Code.",
            skill_examples,
            skill_related,
            tips=f"{skill_location}\n\n{skill_recovery}",
        ),
    )

    @skill.command(
        "install",
        help=_help(
            "Install the bundled Claude Code skill, or replace a previous gevanni installation.",
            skill_examples,
            skill_related,
            tips=f"{skill_location}\n"
            "The .gevanni-skill marker file identifies directories managed by gevanni. "
            "Run this command after installing or updating gevanni to match the skill "
            f"to this version of gev. The installed path is printed.\n\n{skill_recovery}",
        ),
    )
    def skill_install() -> None:
        try:
            destination = install_skill()
        except (OSError, ValueError) as error:
            typer.echo(f"Could not install Claude Code skill: {error}", err=True)
            typer.echo("Check directory permissions; see gev skill install --help.", err=True)
            raise typer.Exit(1) from None
        typer.echo(f"Installed Claude Code skill: {destination}")

    @skill.command(
        "uninstall",
        help=_help(
            "Remove the Claude Code skill only when its .gevanni-skill marker file is present.",
            skill_examples,
            skill_related,
            tips=f"{skill_location}\n"
            "The removed path is printed. If the skill is not installed, this command "
            f"reports that and succeeds. Other skills are kept.\n\n{skill_recovery}",
        ),
    )
    def skill_uninstall() -> None:
        try:
            destination, removed = uninstall_skill()
        except (OSError, ValueError) as error:
            typer.echo(f"Could not uninstall Claude Code skill: {error}", err=True)
            typer.echo("Check directory permissions; see gev skill uninstall --help.", err=True)
            raise typer.Exit(1) from None
        action = "Removed Claude Code skill" if removed else "Claude Code skill not installed"
        typer.echo(f"{action}: {destination}")

    app.add_typer(skill, name="skill")

    @app.command(
        help=_help(
            "Start the Playground and REST API service in one process (requires the server extra).",
            "  gev serve\n  gev serve --open\n"
            "  gev serve --root ./workspace --port 8716 --max-concurrency 8\n"
            "  gev serve --store-dir /data/shared-store",
            "  gev --help              Provider commands, JSON jobs, and troubleshooting.\n"
            "  gev PROVIDER --help     Environment variables to set before service startup.",
            tips="Defaults: root ~/.gevanni, host 127.0.0.1, port 8716, at most 8 simultaneous "
            "tasks across all jobs. The root holds job records and is the base for input paths. "
            "The store holds input and artifact bytes. --open opens the Playground once HTTP "
            "is ready. Provider credentials belong in this process's environment.\n"
            "Cannot write the root: omit --root for ~/.gevanni or choose a writable directory. "
            "Missing server dependencies: install 'gevanni[server]'. Corporate TLS issues: "
            "see `gev --help` for OS certificates and uv --system-certs.\n"
            "Keep this process running while using the CLI or WebUI. Ctrl-C stops the service; "
            "provider work may continue and recorded jobs are recovered on restart.",
        )
    )
    def serve(
        root: Annotated[
            Path | None,
            typer.Option("--root", help="Service working directory (default: ~/.gevanni)"),
        ] = None,
        host: Annotated[
            str, typer.Option("--host", help="Listening address for the REST API and Playground.")
        ] = "127.0.0.1",
        port: Annotated[
            int,
            typer.Option(
                "--port",
                min=1,
                max=65535,
                help="Listening TCP port; match the client's --server or GEVANNI_SERVER_URL.",
            ),
        ] = 8716,
        max_concurrency: Annotated[
            int,
            typer.Option(
                "--max-concurrency",
                min=1,
                help="Maximum simultaneous tasks across all jobs, "
                "also subject to each job's limit.",
            ),
        ] = 8,
        store_dir: Annotated[
            Path | None,
            typer.Option(
                "--store-dir",
                help="Artifact and input store directory (default: saved setting or <root>/store)",
            ),
        ] = None,
        open_browser: Annotated[
            bool,
            typer.Option(
                "--open",
                help="Open the Playground in the default browser after HTTP is ready "
                "(default: do not open).",
            ),
        ] = False,
    ) -> None:
        """Start the Playground and REST API with the optional server extra."""
        try:
            from gevanni.server import serve as run_server

            run_server(
                root if root is not None else Path.home() / ".gevanni",
                host=host,
                port=port,
                max_concurrency=max_concurrency,
                store_dir=store_dir,
                open_browser=open_browser,
            )
        except ModuleNotFoundError as error:
            if (error.name or "").split(".")[0] not in {
                "fastapi",
                "starlette",
                "uvicorn",
                "python_multipart",
                "multipart",
            }:
                raise
            typer.echo("gev serve requires the server extra: install gevanni[server]", err=True)
            raise typer.Exit(1) from None

    for provider in (registry or default_registry()).all():
        app.add_typer(_provider_app(provider), name=provider.name)
    return app


app = create_app()
