"""Delivery of application notices with positioned, secret-safe outcomes."""

import asyncio
import inspect
from dataclasses import replace

from gevanni.core import redact_result, redact_value
from gevanni.server.errors import public_error


async def notify(observer, event, secrets):
    if observer is None:
        return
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
        pass
