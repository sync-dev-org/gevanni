"""Application validation and core execution through public provider operations."""

from gevanni.core import Job as CoreJob
from gevanni.core import Session as CoreSession
from gevanni.core import ValidationResult, validation_error
from gevanni.server.units import GenerationPlan, prepare_unit


class Session(CoreSession):
    def expand(self, job):
        try:
            plan = GenerationPlan(self.provider_type, job, secrets=self.secrets, store=self.store)
        except ValueError as error:
            raise validation_error(error, self.secrets) from None
        self.register_secrets(plan.secrets)
        return plan

    async def run_unit(self, unit, *, on_event=None):
        """Execute a settled task's provider step, retaining explicit execution secrets."""
        self.register_secrets(unit.secrets)
        try:
            unit = prepare_unit(unit, self.provider_type, store=self.store)
        except ValueError as error:
            raise validation_error(error, self.secrets) from None
        job = CoreJob.from_mapping(
            {"app_id": unit.job.app_id, "parameters": unit.job.parameters},
            base_dir=unit.job.base_dir,
        )
        return await self.run(job, parameters=unit.parameters, on_event=on_event)

    def validate(self, job):
        self.expand(job)
        return ValidationResult(app_id=job.app_id)

    def __init__(self, provider, *, store=None, **options):
        super().__init__(provider, store=store, **options)
        self.store = store
