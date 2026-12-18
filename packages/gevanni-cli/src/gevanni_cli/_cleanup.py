"""Keep the failure observed by the owner of a transfer resource."""

from collections.abc import AsyncGenerator, Generator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path


@contextmanager
def preserve_failure(
    failure: BaseException | None, *, removing: Path | None = None
) -> Generator[None, None, None]:
    """Propagate a lone cleanup error and any new cancellation."""
    try:
        yield
    except Exception:
        if failure is None:
            raise
        if removing is not None:
            failure.add_note(f"Could not remove {removing}")


class TransferResource[T]:
    """Close a file or temporary directory without replacing a transfer failure."""

    def __init__(self, resource: AbstractContextManager[T]):
        self.resource = resource

    def __enter__(self) -> T:
        return self.resource.__enter__()

    def __exit__(self, exc_type, exc, traceback) -> None:
        with preserve_failure(exc):
            self.resource.__exit__(exc_type, exc, traceback)


class ClosingIterator[T]:
    """Only the consumer knows whether its loop failed before aclose()."""

    def __init__(self, iterator: AsyncGenerator[T, None]):
        self.iterator = iterator

    async def __aenter__(self) -> AsyncGenerator[T, None]:
        return self.iterator

    async def __aexit__(self, exc_type, exc, traceback) -> None:
        # GeneratorExit is how an explicit aclose() reaches the outer generator.
        with preserve_failure(None if isinstance(exc, GeneratorExit) else exc):
            await self.iterator.aclose()
