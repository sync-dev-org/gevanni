"""Common generation, polling and storage across provider APIs."""

import asyncio
from typing import Any

from gevanni.jobs import Job, OutputJob
from gevanni.media import next_take, save_media
from gevanni.providers.base import Interaction, Provider


class AcceptedInteractionError(RuntimeError):
    def __init__(self, request_id: str | None, status: str, cause: Exception) -> None:
        super().__init__("An accepted interaction could not be processed")
        self.result = {"request_id": request_id, "takes": [], "status": status}
        self.cause = cause


class Runner:
    def __init__(
        self, provider: Provider, *, poll_interval: float = 2.0, poll_timeout: float = 1800.0
    ) -> None:
        self.provider = provider
        self.poll_interval = poll_interval
        self.poll_timeout = poll_timeout

    async def run(self, job: Job) -> dict[str, Any]:
        parameters = self.provider.validate(job)
        take = next_take(job.output_dir)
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
            return await self._result(job, interaction, take)
        except Exception as error:
            raise AcceptedInteractionError(accepted_id, interaction.status, error) from None

    async def fetch(self, job: OutputJob, request_id: str) -> dict[str, Any]:
        self.provider.model_for(job.app_id)
        take = next_take(job.output_dir)
        interaction = await self.provider.fetch(request_id)
        return await self._result(job, interaction, take)

    async def cancel(self, request_id: str) -> dict[str, Any]:
        interaction = await self.provider.cancel(request_id)
        return {"request_id": interaction.request_id, "status": interaction.status}

    async def _result(self, job: OutputJob, interaction: Interaction, take: int) -> dict[str, Any]:
        result = {"request_id": interaction.request_id, "takes": [], "status": interaction.status}
        if interaction.status == "completed":
            if not interaction.media:
                raise ValueError(
                    f"Interaction {interaction.request_id} completed without model media output"
                )
            paths = await save_media(
                job, interaction.media, take=take, download=self.provider.client.download
            )
            result["takes"] = [
                {
                    "take": take,
                    "request_id": interaction.request_id,
                    "batches": [
                        {"batch": batch, "file_path": str(path)}
                        for batch, path in enumerate(paths, start=1)
                    ],
                }
            ]
        return result
