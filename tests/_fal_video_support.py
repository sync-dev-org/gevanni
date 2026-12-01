"""Job adapters for parameter tests migrated from falx (00425e8)."""

from gevanni.core.providers._fal_models import FalModel
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

BaseFalConfig = FalModel
SUPPORTED_APP_IDS = frozenset(FalProvider.models)
config_class_for_app_id = FalProvider.model_for


def parameter_values(payload):
    """Separate job metadata from the provider parameters under test."""
    return {key: value for key, value in payload.items() if key != "app_id"}


def validate_parameters(app_id, parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


def validate_payload(payload):
    return validate_parameters(payload["app_id"], parameter_values(payload))
