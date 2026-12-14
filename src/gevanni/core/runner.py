"""One provider generation, notifications, polling and output streams."""

import asyncio
import inspect
import json
from collections.abc import AsyncIterator, Iterable
from contextlib import aclosing
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial

from gevanni.core.errors import AcceptedInteractionError, public_error
from gevanni.core.events import GenerationEvent, GenerationObserver
from gevanni.core.http import _GenerationStopped, generation_submission
from gevanni.core.jobs import Job
from gevanni.core.media import Media
from gevanni.core.models import Model
from gevanni.core.providers.base import NO_VALUE, Interaction, Provider
from gevanni.core.results import (
    Artifact,
    InteractionReference,
    Result,
    redact_result,
    redact_value,
)


def _continue_interaction(
    interaction: Interaction,
    *,
    reference: InteractionReference | None = None,
    previous: Interaction | None = None,
    model: str | None = None,
) -> Interaction:
    if previous is not None:
        reference = previous.reference
    current = interaction.reference or reference or InteractionReference(interaction.request_id)
    current = replace(
        current,
        request_id=reference.request_id if reference is not None else current.request_id,
        model=current.model or (reference.model if reference is not None else None) or model,
        status_url=current.status_url or (reference.status_url if reference is not None else None),
        cancel_url=current.cancel_url or (reference.cancel_url if reference is not None else None),
        external_destination=current.external_destination
        or (reference.external_destination if reference is not None else None),
        deployment_id=(reference.deployment_id if reference is not None else None)
        or current.deployment_id,
    )
    return replace(
        interaction,
        reference=current,
        metadata={**(previous.metadata if previous is not None else {}), **interaction.metadata},
    )


def _accepted_error(interaction: Interaction, cause: Exception) -> AcceptedInteractionError:
    return AcceptedInteractionError(
        interaction.reference.request_id,
        interaction.status,
        cause,
        reference=interaction.reference,
        provider_status=interaction.provider_status,
        metadata=interaction.metadata,
        receipt=interaction.receipt,
    )


async def _notify(
    observer: GenerationObserver | None, event: GenerationEvent, secrets: Iterable[str]
) -> None:
    if observer is None:
        return
    # Give observers secret-safe copies, so their mutations cannot affect the run.
    event = replace(
        event,
        job=event.job.model_copy(update=redact_value(event.job.model_dump(), secrets)),
        result=redact_result(event.result, secrets) if event.result is not None else None,
        error=public_error(event.error, secrets) if event.error is not None else None,
    )
    try:
        pending = observer(event)
        if inspect.isawaitable(pending):
            await pending
    except asyncio.CancelledError:
        if asyncio.current_task().cancelling():
            raise
    except Exception:
        # Persistence/display failures belong to the caller, not to the generation.
        pass


class Runner:
    def __init__(
        self,
        provider: Provider,
        *,
        poll_interval: float | None = None,
        poll_timeout: float | None = None,
    ) -> None:
        self.provider = provider
        self.poll_interval = poll_interval
        self.poll_timeout = poll_timeout

    async def run(self, job: Job, parameters: Model, *, on_event=None, stop=None) -> Result:
        poll_interval = self.poll_interval
        if poll_interval is None:
            poll_interval = (
                parameters.poll_interval if parameters.poll_interval is not None else 2.0
            )
        poll_timeout = self.poll_timeout
        if poll_timeout is None:
            poll_timeout = (
                parameters.poll_timeout if parameters.poll_timeout is not None else 1800.0
            )
        metadata = (
            {"seed": getattr(parameters, parameters.seed_field)}
            if parameters.seed_field is not None
            else {}
        )
        interaction = None
        event_job = job
        submitted_at = datetime.now(UTC).isoformat()

        async def accepted(current: Interaction) -> None:
            nonlocal interaction
            interaction = _continue_interaction(current, model=job.app_id)
            interaction = replace(interaction, metadata={**interaction.metadata, **metadata})
            result = self._public_result(interaction)
            result = replace(
                result,
                metadata={**result.metadata, "submitted_at": submitted_at},
            )
            await _notify(
                on_event,
                GenerationEvent("accepted", event_job, result=result),
                self.provider.secrets,
            )

        try:
            with generation_submission(stop):
                created = (
                    await self.provider.create(job, parameters)
                    if on_event is None
                    else await self.provider.create_with_notifications(
                        job, parameters, on_accepted=accepted
                    )
                )
            interaction = _continue_interaction(
                created,
                previous=interaction,
                model=job.app_id,
            )
            interaction = replace(interaction, metadata={**interaction.metadata, **metadata})
            await _notify(
                on_event,
                GenerationEvent(
                    "submitted",
                    event_job,
                    result=replace(
                        self._public_result(interaction),
                        metadata={**interaction.metadata, "submitted_at": submitted_at},
                    ),
                ),
                self.provider.secrets,
            )
            refresh = (
                self.provider.idempotency_header is not None
                and interaction.status != "in_progress"
                and interaction.reference.request_id is not None
                and interaction.reference.can_fetch
            )
            interaction = await self._wait(
                interaction, poll_interval, poll_timeout, refresh=refresh
            )
            result = self._result(interaction)
            if result.status == "completed":
                result = replace(result, metadata={**result.metadata, "submitted_at": submitted_at})
            await _notify(
                on_event,
                GenerationEvent("finished", event_job, result=result),
                self.provider.secrets,
            )
            return result
        except _GenerationStopped:
            result = Result(None, "not_submitted")
            await _notify(
                on_event,
                GenerationEvent("finished", event_job, result=result),
                self.provider.secrets,
            )
            return result
        except Exception as error:
            if isinstance(error, AcceptedInteractionError):
                if metadata:
                    error.result = replace(
                        error.result, metadata={**error.result.metadata, **metadata}
                    )
                if interaction is None:
                    await accepted(
                        Interaction(
                            error.request_id,
                            error.status,
                            reference=error.reference,
                            provider_status=error.result.provider_status,
                            metadata=error.result.metadata,
                            receipt=error.result.receipt,
                        )
                    )
            elif interaction is not None:
                error = _accepted_error(interaction, error)
            await _notify(
                on_event,
                GenerationEvent(
                    "finished",
                    event_job,
                    result=error.result if isinstance(error, AcceptedInteractionError) else None,
                    error=error,
                ),
                self.provider.secrets,
            )
            raise error from None

    async def _wait(self, interaction, interval, timeout, stop=None, *, refresh=False, poll=True):
        try:
            async with asyncio.timeout(timeout):
                if refresh:
                    reference = self.provider.operation_reference(interaction.reference, "fetch")
                    interaction = _continue_interaction(
                        await self.provider.fetch(reference), previous=interaction
                    )
                while poll and interaction.status == "in_progress":
                    if stop is not None and stop.is_set():
                        break
                    reference = self.provider.operation_reference(interaction.reference, "fetch")
                    await asyncio.sleep(interval)
                    interaction = _continue_interaction(
                        await self.provider.fetch(reference), previous=interaction
                    )
        except TimeoutError:
            raise _accepted_error(
                interaction,
                TimeoutError("Timed out waiting for the interaction; use fetch to resume"),
            ) from None
        except AcceptedInteractionError:
            raise
        except Exception as error:
            raise _accepted_error(interaction, error) from None
        return interaction

    async def fetch(self, reference, *, wait=False, on_event=None, stop=None):
        reference = self.provider.operation_reference(reference, "fetch")
        interaction = Interaction(reference.request_id, "in_progress", reference=reference)
        model = self.provider.model_for(reference.model) if reference.model else None
        interval = (
            self.poll_interval
            if self.poll_interval is not None
            else getattr(model, "poll_interval", None)
        )
        timeout = (
            self.poll_timeout
            if self.poll_timeout is not None
            else getattr(model, "poll_timeout", None)
        )
        if not wait:
            try:
                async with asyncio.timeout(1800.0 if timeout is None else timeout):
                    interaction = _continue_interaction(
                        await self.provider.fetch(reference), reference=reference
                    )
            except TimeoutError:
                raise _accepted_error(
                    interaction,
                    TimeoutError("Timed out waiting for the interaction; use fetch to resume"),
                ) from None
            try:
                return self._result(interaction)
            except Exception as error:
                raise _accepted_error(interaction, error) from None
        try:
            interaction = await self._wait(
                interaction,
                2.0 if interval is None else interval,
                1800.0 if timeout is None else timeout,
                stop,
                refresh=True,
                poll=wait,
            )
            return self._result(interaction)
        except AcceptedInteractionError:
            raise
        except Exception as error:
            raise _accepted_error(interaction, error) from None

    async def cancel(self, request_id: InteractionReference | str) -> Result:
        reference = self.provider.operation_reference(request_id, "cancel")
        interaction = await self.provider.cancel(reference)
        if interaction is None:
            reference = self.provider.operation_reference(reference, "fetch")
            interaction = await self.provider.fetch(reference)
        interaction = _continue_interaction(interaction, reference=reference)
        return self._public_result(interaction)

    def _public_result(self, interaction: Interaction) -> Result:
        return redact_result(
            Result(
                interaction.reference.request_id,
                interaction.status,
                reference=interaction.reference,
                provider_status=interaction.provider_status,
                metadata=interaction.metadata,
                receipt=interaction.receipt,
                submission=interaction.submission,
            ),
            self.provider.secrets,
        )

    def _result(self, interaction: Interaction) -> Result:
        result = self._public_result(interaction)
        if interaction.status != "completed":
            return result
        result = replace(
            result, metadata={**result.metadata, "completed_at": datetime.now(UTC).isoformat()}
        )
        media = () if result.receipt is not None else interaction.media
        if not media and result.receipt is None:
            if interaction.value is NO_VALUE:
                raise ValueError(
                    f"Interaction {interaction.request_id} completed without model media output"
                )
            value = redact_value(interaction.value, self.provider.secrets)
            media = (
                Media(
                    "application/json",
                    data=(
                        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
                    ).encode("utf-8"),
                ),
            )
        artifacts = tuple(
            Artifact(
                item.mime_type,
                item.data
                if item.data is not None
                else partial(self._open_download, interaction, item),
                item.extension_hint,
            )
            for item in media
        )
        return replace(result, artifacts=artifacts)

    def _open_download(self, interaction: Interaction, media: Media):
        return aclosing(self._download(interaction, media))

    async def _download(self, interaction: Interaction, media: Media) -> AsyncIterator[bytes]:
        try:
            async with aclosing(
                self.provider.client.download_chunks(
                    media.url, authenticated=media._authenticated_download
                )
            ) as chunks:
                async for chunk in chunks:
                    yield chunk
        except Exception as error:
            raise public_error(_accepted_error(interaction, error), self.provider.secrets) from None
