"""Provider accessory operations owned by the service, without CLI dependencies."""

import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from starlette.concurrency import run_in_threadpool

from gevanni.core.errors import public_error, validation_error
from gevanni.core.http import RestClient
from gevanni.core.inputs import InputFile, materialize
from gevanni.core.jobs import parameter_secrets
from gevanni.core.providers.topaz.models import ImageJobConfig
from gevanni.core.results import redact_value
from gevanni.server.paths import resolve_path
from gevanni.server.schema import Job


@asynccontextmanager
async def _provider(provider_type, transport, *, secrets=()):
    known = provider_type.known_secrets() | set(secrets)
    try:
        config = provider_type.resolve_config()
        known.update(provider_type.config_secrets(config))
        async with RestClient(
            config.base_url,
            headers_provider=lambda method, url: provider.headers(method, url),
            error_parser=provider_type.parse_error,
            transport=transport,
        ) as client:
            provider = provider_type(client, config=config)
            provider.secrets = known
            yield provider
    except Exception as error:
        raise public_error(error, known) from None


def _copy_upload(upload, path):
    with path.open("wb") as target:
        shutil.copyfileobj(upload.file, target)


async def upload_file(provider_type, upload, *, transport):
    """Keep the uploaded bytes only for the duration of fal's CDN transfer."""
    filename = Path(upload.filename or "file").name
    if filename in {"", ".", ".."}:
        filename = "file"
    with TemporaryDirectory(prefix="gevanni-upload-") as directory:
        path = Path(directory) / filename
        await run_in_threadpool(_copy_upload, upload, path)
        async with _provider(provider_type, transport) as provider:
            url = await provider.upload_file(path)
            return redact_value({"url": url}, provider.secrets)


def _estimate_parameters(provider_type, payload, root, store):
    try:
        job = Job.from_mapping(payload, base_dir=root)
        parameters = provider_type.validate(job, store=store)
        for path in provider_type.local_inputs(parameters):
            if not isinstance(path, InputFile):
                resolve_path(root, path)
        return parameters
    except ValueError as error:
        raise validation_error(error, provider_type.known_secrets()) from None


def _image_fields(parameters):
    if parameters.source_file is None:
        raise ValueError("Image estimate requires source_path")
    with materialize(parameters.source_file) as source:
        try:
            import cv2
        except ModuleNotFoundError:
            raise ValueError("Install gevanni[media] to read local media metadata") from None
        image = cv2.imread(str(source))
    if image is None:
        raise ValueError("Could not read source image dimensions")
    height, width = image.shape[:2]
    fields = parameters.to_form_fields()
    fields.update(input_width=str(width), input_height=str(height))
    return fields


async def estimate_job(provider_type, payload, *, root, store, transport):
    """Resolve inputs against the service root/store and retain Topaz's estimate payload."""
    parameters = await run_in_threadpool(_estimate_parameters, provider_type, payload, root, store)
    try:
        if isinstance(parameters, ImageJobConfig):
            fields = await run_in_threadpool(_image_fields, parameters)
        elif parameters.express:
            raise ValueError("Express video estimates are available only after submission")
    except ValueError as error:
        raise validation_error(error, provider_type.known_secrets()) from None
    async with _provider(
        provider_type, transport, secrets=parameter_secrets(parameters)
    ) as provider:
        if isinstance(parameters, ImageJobConfig):
            response = await provider.client.request("POST", "image/v1/estimate-gen", data=fields)
        else:
            response = await provider.client.request(
                "POST", "video/", json=parameters.to_create_request_payload(), create=True
            )
        return redact_value(response.json(), provider.secrets)


async def account_credits(provider_type, *, transport):
    async with _provider(provider_type, transport) as provider:
        response = await provider.client.request("GET", "account/v1/credits/balance", retry=True)
        return redact_value(response.json(), provider.secrets)
