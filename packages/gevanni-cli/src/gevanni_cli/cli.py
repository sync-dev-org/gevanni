"""The gev command line client."""

import argparse
import asyncio
import io
import json
import os
import sys
from importlib.metadata import version
from pathlib import Path

import httpx

from gevanni_cli._cleanup import ClosingIterator
from gevanni_cli._output import stdout_json, write_artifact
from gevanni_cli._recovery import retry
from gevanni_cli._skill_cli import install_skill, uninstall_skill
from gevanni_cli.client import (
    _CLI_CONNECTION_ERRORS,
    Client,
    ServiceConnectionError,
    ServiceError,
    _error_message,
    _ErrorBodyReadFailure,
    _UnexpectedEventStream,
)

_SKILL_HELP = """Destination: <CLAUDE_CONFIG_DIR>/skills/gevanni, or ~/.claude/skills/gevanni.
Install and uninstall work offline.

Examples:
  gev skill install
  gev skill uninstall

Related:
  gev --help

Troubleshooting:
  Back up and move an existing path without .gevanni-skill, or choose a
  different CLAUDE_CONFIG_DIR. You need write access to the skills directory.
"""


def _skill(options: argparse.Namespace) -> int:
    operation = options.operation
    try:
        if operation == "install":
            path = install_skill()
            message = "Installed Claude Code skill"
        else:
            path, removed = uninstall_skill()
            message = "Removed Claude Code skill" if removed else "Claude Code skill not installed"
    except (OSError, ValueError) as error:
        print(f"Could not {operation} Claude Code skill: {error}", file=sys.stderr)
        print(f"Check directory permissions. See gev skill {operation} --help.", file=sys.stderr)
        return 1
    print(f"{message}: {path}")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gev",
        usage="gev [--server URL] {providers,skill,PROVIDER} ...",
        description="Generate and retrieve media jobs through a configured backend.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Providers and commands:\n"
            "  gev providers                      List providers from the backend.\n"
            "  gev PROVIDER --help                 Show operations for a provider.\n"
            "  gev PROVIDER validate -c job.json   Check a job before sending it.\n"
            "  gev PROVIDER run -c job.json        Generate and save artifacts.\n"
            "  gev skill --help                   Manage the bundled Claude Code skill.\n\n"
            "Set GEVANNI_SERVER_URL or pass --server URL. "
            "Connect to the standard server (gevanni serve) or a gevanni-webui backend."
        ),
    )
    parser.add_argument("--version", action="version", version=f"gev {version('gevanni-cli')}")
    commands = parser.add_subparsers(dest="command", required=True)
    providers = commands.add_parser(
        "providers",
        help="List providers available on the backend.",
        description="List the provider names supplied by the configured backend.",
    )
    _server_option(providers)
    providers.set_defaults(handler=_remote, operation="providers")
    skill = commands.add_parser(
        "skill",
        help="Install or remove the bundled Claude Code skill.",
        epilog=_SKILL_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    operations = skill.add_subparsers(dest="operation", required=True)
    for name, description in (
        ("install", "Install or refresh the bundled Claude Code skill."),
        ("uninstall", "Remove a Claude Code skill installed by gev."),
    ):
        command = operations.add_parser(
            name,
            help=description,
            description=description,
            epilog=_SKILL_HELP,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        command.set_defaults(handler=_skill)
    return parser


_ACTIVE = {"queued", "pending", "accepted", "waiting", "running", "in_progress"}
_NO_SSE = {404, 405, 406, 501}
_POLL_INTERVAL = 0.25


def _server_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--server", metavar="URL", help="Server URL (overrides GEVANNI_SERVER_URL)."
    )


def _positive(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError("use a positive integer")
    return number


def _provider_parser(provider: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=f"gev {provider}",
        description="Validate, submit, retrieve, or manage jobs on the configured backend.",
        epilog="See gev providers for available names and gev --help for connection setup.",
    )
    operations = parser.add_subparsers(dest="operation", required=True)
    descriptions = {
        "models": "List models available on the backend.",
        "schema": "Get a model's parameter schema.",
        "upload-input": "Upload local input files and show their backend descriptors.",
        "validate": "Check a JSON job before submitting it.",
        "run": "Submit and wait for a job, then save files locally.",
        "fetch": "Get the current job and task states.",
        "cancel": "Request cancellation of unfinished tasks.",
        "retry": "Recover results the provider already accepted, without submitting a job.",
        "delete": (
            "Request deletion of the history record for one job. "
            "The standard server has no job history to delete. "
            "Original files are preserved in the artifact store. "
            "If the server refuses deletion while the job is running, cancel it or wait for it "
            "to finish."
        ),
        "download": "Download one artifact to a new local filename.",
        "export": "Save a job's artifacts and job.json under a local output directory.",
    }
    if provider == "fal":
        descriptions["upload"] = "Upload local files to fal.ai and print their CDN URLs."
    if provider == "topaz":
        descriptions.update(estimate="Estimate a job's cost.", credits="Show available credits.")
    for operation, description in descriptions.items():
        config = operation in {"run", "validate", "estimate"}
        by_id = operation in {"fetch", "cancel", "delete", "export", "download"}
        examples = {
            "schema": " MODEL",
            "upload": " input.png",
            "upload-input": " input.png",
            "download": " --task 1 --artifact 1 --output image.png",
        }
        arguments = " -c job.json" if config else " --job-id JOB_ID" if by_id else ""
        example = f"gev {provider} {operation}{arguments}{examples.get(operation, '')}"
        related = f"gev {provider} --help"
        if operation == "delete":
            related = f"gev {provider} cancel and gev {provider} fetch"
        epilog = (
            f"Examples: {example}. Related: {related}. "
            "If the backend cannot be reached, check --server or GEVANNI_SERVER_URL."
        )
        if operation == "retry":
            epilog = (
                f"Recover from a saved record: gev {provider} retry --job-record JOB_ID/job.json\n"
                f"Look up a running backend's job: gev {provider} retry --job-id JOB_ID --task 2\n"
                f"Recover from a typed reference: gev {provider} retry "
                """--reference '{"request_id":"REQUEST_ID","model":"PROVIDER/MODEL"}'\n"""
                "Use the model and reference fields returned by the provider. "
                "This command never submits a generation."
            )
        subparser = operations.add_parser(
            operation,
            description=description,
            help=description,
            epilog=epilog,
            formatter_class=(
                argparse.RawDescriptionHelpFormatter
                if operation == "retry"
                else argparse.HelpFormatter
            ),
        )
        subparser.set_defaults(handler=_remote, provider=provider)
        _server_option(subparser)
        if config:
            subparser.add_argument(
                "-c", "--config", type=Path, required=True, help="JSON job file."
            )
        if by_id:
            subparser.add_argument(
                "--job-id", required=True, help="Job ID returned by the backend."
            )
        if operation in {"run", "export"}:
            subparser.add_argument(
                "--out", type=Path, default=Path(), help="Local output directory."
            )
        if operation == "retry":
            sources = subparser.add_mutually_exclusive_group()
            sources.add_argument(
                "--job-record",
                type=Path,
                metavar="PATH",
                help="Read a saved job.json and write its artifacts in the same directory.",
            )
            sources.add_argument("--job-id", help="Read the job from the configured backend.")
            sources.add_argument(
                "--reference",
                metavar="JSON",
                help="Provider reference as a JSON object with request_id.",
            )
            subparser.add_argument(
                "--task",
                type=_positive,
                metavar="NUMBER",
                help="Recover one task. By default recover unsaved tasks with provider references.",
            )
            subparser.add_argument(
                "--out",
                type=Path,
                metavar="DIR",
                help="Output root for --job-id and --reference (default: current directory).",
            )
            subparser.set_defaults(retry_parser=subparser)
        if operation == "run":
            subparser.add_argument("-n", "--iterations", type=_positive)
            subparser.add_argument("--max-concurrency", type=_positive)
        if operation == "download":
            subparser.add_argument("--task", type=_positive, required=True)
            subparser.add_argument("--artifact", type=_positive, required=True)
            subparser.add_argument("--output", type=Path, required=True, help="New local filename.")
        if operation in {"upload", "upload-input"}:
            subparser.add_argument("files", type=Path, nargs="+", help="Local input files.")
        if operation == "schema":
            subparser.add_argument("model", help="Model app ID from the models command.")
    return parser


def _read_job(path: Path) -> dict:
    path = path.expanduser()
    if path.suffix.lower() in {".yaml", ".yml"}:
        raise ValueError("Use a JSON job file (.json); YAML jobs are not supported")
    with path.open(encoding="utf-8-sig") as source:
        job = json.load(source)
    if not isinstance(job, dict):
        raise ValueError("The job must be a JSON object")
    return job


async def _wait_for_job(client: Client, job_id: str) -> dict:
    use_sse = True
    while True:
        if use_sse:
            try:
                async with ClosingIterator(client.iter_events(job_id)) as events:
                    async for snapshot in events:
                        if snapshot["status"] not in _ACTIVE:
                            break
            except (ServiceConnectionError, _ErrorBodyReadFailure) as error:
                if not error._read_interrupted:
                    raise
            except _UnexpectedEventStream:
                use_sse = False
            except ServiceError as error:
                if error.status_code not in _NO_SSE:
                    raise
                use_sse = False
        snapshot = await client.get_job(job_id)
        if snapshot["status"] not in _ACTIVE:
            return snapshot
        await asyncio.sleep(_POLL_INTERVAL)


def _print_json(value: object) -> None:
    print(stdout_json(value, indent=2))


def _report(snapshot: dict, *, cancel: bool = False) -> int:
    _print_json({key: snapshot[key] for key in ("id", "status", "tasks") if key in snapshot})
    errors = False
    for task in snapshot.get("tasks", []):
        error = task.get("error")
        if cancel and task.get("cancellation"):
            error = task["cancellation"].get("error") or error
        if error:
            print(f"Task {task['number']}: {_error_message(error)}", file=sys.stderr)
            errors = True
        for warning in task.get("helper_warnings", []):
            print(f"Task {task['number']}: {warning['message']}", file=sys.stderr)
    if errors:
        return 1
    finished = {"cancelled", "completed", "not_submitted"} if cancel else _ACTIVE | {"completed"}
    return (
        2
        if any(
            task.get("status", "completed") not in finished for task in snapshot.get("tasks", [])
        )
        else 0
    )


async def _run_remote(options: argparse.Namespace, server: str) -> int:
    operation = options.operation
    identifier = getattr(options, "job_id", None)
    job = _read_job(options.config) if getattr(options, "config", None) else None
    try:
        async with Client(server) as client:
            if operation in {"validate", "run"}:
                job = await client.upload_job_inputs(
                    options.provider, job, base_dir=options.config.expanduser().parent
                )
            if (
                operation == "upload-input"
                and options.provider not in (await client.list_providers())["providers"]
            ):
                raise ValueError(f"The backend does not offer provider {options.provider}")
            match operation:
                case "providers":
                    for name in (await client.list_providers())["providers"]:
                        print(name)
                case "models":
                    for name in (await client.list_models(options.provider))["models"]:
                        print(name)
                case "schema":
                    _print_json(await client.get_schema(options.provider, options.model))
                case "upload-input" | "upload":
                    failed = False
                    upload = (
                        client.upload_input if operation == "upload-input" else client.fal_upload
                    )
                    for file in options.files:
                        try:
                            result = await upload(file)
                            if operation == "upload-input":
                                _print_json(result)
                            else:
                                print(f"{file}\t{result['url']}")
                        except _CLI_CONNECTION_ERRORS:
                            raise
                        except (OSError, ValueError) as error:
                            print(f"{file}: {error}", file=sys.stderr)
                            failed = True
                    return int(failed)
                case "validate":
                    result = await client.validate_job(options.provider, job)
                    print(f"valid: {result['app_id']}")
                case "run":
                    for name in ("iterations", "max_concurrency"):
                        if (value := getattr(options, name)) is not None:
                            job[name] = value
                    accepted = await client.submit_job(options.provider, job)
                    identifier = accepted["id"]
                    print(f"Job accepted: {identifier}", file=sys.stderr)
                    snapshot = await _wait_for_job(client, identifier)
                    try:
                        await client.export_job(identifier, out=options.out, snapshot=snapshot)
                    except (OSError, ValueError, *_CLI_CONNECTION_ERRORS) as error:
                        reason = (
                            "Artifact download failed"
                            if isinstance(error, _CLI_CONNECTION_ERRORS)
                            else str(error)
                        )
                        print(
                            f"Could not save local output for job {identifier}: {reason}",
                            file=sys.stderr,
                        )
                        return 1
                    return _report(snapshot)
                case "fetch":
                    return _report(await client.get_job(identifier))
                case "retry":
                    return await retry(
                        client,
                        options.provider,
                        job_id=identifier,
                        job_record=options.job_record,
                        reference_text=options.reference,
                        task_number=options.task,
                        out=options.out or Path(),
                    )
                case "cancel":
                    return _report(await client.cancel_job(identifier), cancel=True)
                case "delete":
                    result = await client.delete_job(identifier)
                    if result.get("deleted") is False:
                        print(
                            f"No record deleted for job {identifier}. "
                            "The server has no job history."
                        )
                    else:
                        print(f"Job deleted: {identifier}")
                case "export":
                    for path in await client.export_job(identifier, out=options.out):
                        print(path)
                case "download":
                    path = options.output.expanduser()
                    await write_artifact(
                        path, client.download_artifact(identifier, options.task, options.artifact)
                    )
                    print(path)
                case "estimate":
                    _print_json(await client.topaz_estimate(job))
                case "credits":
                    _print_json(await client.topaz_credits())
    except asyncio.CancelledError:
        if identifier:
            print(f"Stopped waiting. Job ID: {identifier}", file=sys.stderr)
        raise
    except _CLI_CONNECTION_ERRORS:
        if identifier:
            print(f"Job ID: {identifier}", file=sys.stderr)
        raise
    return 0


def _remote(options: argparse.Namespace) -> int:
    job_id = getattr(options, "job_id", None)
    if job_id is not None and not job_id.strip():
        print("The job ID must not be empty", file=sys.stderr)
        return 1
    server = options.server if options.server is not None else os.environ.get("GEVANNI_SERVER_URL")
    if not server:
        print("Set the server URL with --server URL or GEVANNI_SERVER_URL.", file=sys.stderr)
        return 1
    try:
        return asyncio.run(_run_remote(options, server))
    except KeyboardInterrupt:
        return 130
    except _CLI_CONNECTION_ERRORS:
        print(
            f"Cannot connect to the backend at {server}. Check --server or GEVANNI_SERVER_URL.",
            file=sys.stderr,
        )
    except (OSError, ValueError, KeyError, TypeError, httpx.InvalidURL) as error:
        print(error, file=sys.stderr)
        if (
            options.operation == "delete"
            and isinstance(error, ServiceError)
            and error.status_code == 409
        ):
            command = f"gev {options.provider} cancel --job-id {job_id}"
            if options.server is not None:
                command += f" --server {server}"
            print(
                f"Cancel with {command} or wait for processing to finish, then retry.",
                file=sys.stderr,
            )
    return 1


def main(argv: list[str] | None = None) -> int:
    if isinstance(sys.stdout, io.TextIOWrapper) and sys.stdout.errors == "strict":
        # A path that stdout cannot encode must not turn a saved result into a failure.
        sys.stdout.reconfigure(errors="backslashreplace")
    arguments = sys.argv[1:] if argv is None else argv
    connection = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    _server_option(connection)
    settings, arguments = connection.parse_known_args(arguments)
    if not arguments or arguments[0].startswith("-") or arguments[0] in {"skill", "providers"}:
        options = _build_parser().parse_args(arguments)
    else:
        provider, *operations = arguments
        options = _provider_parser(provider).parse_args(operations)
        if options.operation == "retry":
            if options.job_record is None and options.job_id is None and options.reference is None:
                options.retry_parser.error(
                    "Supply --job-record, --job-id or --reference. The provider may have accepted "
                    "the generation. Sending the job again may create a separate generation."
                )
            if options.reference is not None and options.task is not None:
                options.retry_parser.error("--task requires --job-record or --job-id")
            if options.job_record is not None and options.out is not None:
                options.retry_parser.error("--out applies to --job-id and --reference")
    options.server = settings.server
    return options.handler(options)
