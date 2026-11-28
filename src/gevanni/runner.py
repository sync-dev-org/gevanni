"""Common generation, polling and storage across provider APIs."""

import asyncio

from gevanni.errors import AcceptedInteractionError
from gevanni.jobs import Job, Output, OutputJob, StoredJob
from gevanni.media import next_take, save_media
from gevanni.models import Model
from gevanni.providers.base import Interaction, Provider
from gevanni.results import Artifact, Result


class Runner:
    def __init__(
        self, provider: Provider, *, poll_interval: float = 2.0, poll_timeout: float = 1800.0
    ) -> None:
        self.provider = provider
        self.poll_interval = poll_interval
        self.poll_timeout = poll_timeout

    async def run(
        self, job: Job, *, output: Output | None = None, parameters: Model | None = None
    ) -> Result:
        parameters = parameters if parameters is not None else self.provider.validate(job)
        if output is None and isinstance(job, StoredJob):
            output = job
        interaction = await self.provider.create(job, parameters)
        accepted_id = interaction.request_id
        try:
            try:
                async with asyncio.timeout(self.poll_timeout):
                    while interaction.status == "in_progress":
                        await asyncio.sleep(self.poll_interval)
                        interaction = await self.provider.fetch(accepted_id)
            except TimeoutError:
                raise TimeoutError(
                    "Timed out waiting for the interaction; use fetch to resume"
                ) from None
            return await self._result(output, interaction)
        except Exception as error:
            raise AcceptedInteractionError(accepted_id, interaction.status, error) from None

    async def fetch(
        self, job: OutputJob | None, request_id: str, *, output: Output | None = None
    ) -> Result:
        if job is not None:
            self.provider.model_for(job.app_id)
            output = job
        interaction = await self.provider.fetch(request_id)
        try:
            return await self._result(output, interaction)
        except Exception as error:
            raise AcceptedInteractionError(request_id, interaction.status, error) from None

    async def cancel(self, request_id: str) -> Result:
        interaction = await self.provider.cancel(request_id)
        return Result(request_id=interaction.request_id, status=interaction.status)

    async def _result(self, output: Output | None, interaction: Interaction) -> Result:
        artifacts: tuple[Artifact, ...] = ()
        take = None
        if interaction.status == "completed":
            if not interaction.media:
                raise ValueError(
                    f"Interaction {interaction.request_id} completed without model media output"
                )
            if output is None:
                artifacts = tuple(
                    [
                        Artifact(
                            mime_type=item.mime_type,
                            data=item.data
                            if item.data is not None
                            else await self.provider.client.download(item.url),
                        )
                        for item in interaction.media
                    ]
                )
            else:
                # No await separates scanning from save_media's exclusive mkdir. Other tasks
                # on this loop see the reserved directory before they choose their take.
                take = next_take(output.output_dir)
                paths = await save_media(
                    output, interaction.media, take=take, download=self.provider.client.download
                )
                artifacts = tuple(
                    Artifact(mime_type=item.mime_type, file_path=path)
                    for item, path in zip(interaction.media, paths, strict=True)
                )
        return Result(interaction.request_id, interaction.status, artifacts, take)
