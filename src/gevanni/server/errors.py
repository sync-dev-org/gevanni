"""Whole-job failures retaining ordered outcomes and generation positions."""

from gevanni.core import AcceptedInteractionError, GevanniError
from gevanni.core.errors import public_error as core_public_error
from gevanni.core.results import redact_result
from gevanni.server.results import MatrixResult, Result, _redact_matrix_result


class GenerationBatchError(GevanniError):
    """Ordered outcomes from a run in which one or more generations raised exceptions."""

    def __init__(
        self,
        results: tuple[Result | None, ...],
        errors: tuple[GevanniError | None, ...],
        *,
        matrix_result: MatrixResult | None = None,
    ) -> None:
        super().__init__("One or more generations could not be processed")
        self.results = results
        self.errors = errors
        self.matrix_result = matrix_result


def public_error(error, secrets):
    if isinstance(error, GenerationBatchError):
        cleaned = GenerationBatchError(
            tuple(redact_result(r, secrets) if r is not None else None for r in error.results),
            tuple(public_error(e, secrets) if e is not None else None for e in error.errors),
            matrix_result=_redact_matrix_result(error.matrix_result, secrets)
            if error.matrix_result is not None
            else None,
        )
    else:
        cleaned = core_public_error(error, secrets)
    cleaned.iteration = getattr(error, "iteration", None)
    cleaned.cell = getattr(error, "cell", None)
    if isinstance(cleaned, AcceptedInteractionError):
        cleaned.result = Result(
            **vars(cleaned.result), iteration=cleaned.iteration, cell=cleaned.cell
        )
    return cleaned
