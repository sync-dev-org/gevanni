"""Provider input fixtures belonging to gevanni.core."""

import pytest

from gevanni.core.providers.topaz.models import ExternalStorage


@pytest.fixture
def external_storage_secrets():
    def secrets(parameters):
        values = set()
        for key in ("source_external", "destination_external"):
            if parameters.get(key):
                external = ExternalStorage.model_validate(parameters[key])
                values.update(external.configured_secret_values())
        return values

    return secrets
