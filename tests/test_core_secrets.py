"""Known credentials follow provider operations through results, notices and restored units."""

import asyncio
import json

import httpx
import pytest
from provider_example import ExampleConfig, ExampleProvider
from pydantic import BaseModel

from gevanni.core import AcceptedInteractionError, Job, Model, Session
from gevanni.core.providers.base import Interaction


class NestedCredential(BaseModel):
    token: str

    def configured_secret_values(self):
        return {self.token}


class SecretParameters(Model):
    credential: str
    nested: NestedCredential
    restored_value: str = ""

    def configured_secret_values(self):
        return {self.credential}


class EchoProvider(ExampleProvider):
    models = {"secret-model": SecretParameters}

    @classmethod
    def known_secrets(cls):
        return {"synthetic-known-provider-key"}

    def __init__(self, client, *, config=None):
        super().__init__(client, config=config)
        self.secrets.add("synthetic-constructor-key")

    async def create(self, job, parameters):
        self.payload = {
            "credential": parameters.credential,
            "nested": parameters.nested.token,
            "restored": parameters.restored_value,
            "known": "synthetic-known-provider-key",
            "configured": self._config.api_key,
            "constructor": "synthetic-constructor-key",
            "ordinary": 42,
        }
        return Interaction("accepted", "in_progress", metadata=dict(self.payload))

    async def fetch(self, reference):
        self.secrets.add("synthetic-refreshed-key")
        self.payload["refreshed"] = "synthetic-refreshed-key"
        return Interaction(
            "accepted", "completed", metadata=dict(self.payload), value=dict(self.payload)
        )


def no_http(request):
    raise AssertionError("The provider returns synthetic responses without HTTP")


def session_options():
    return {
        "config": ExampleConfig(api_key="synthetic-configured-key"),
        "transport": httpx.MockTransport(no_http),
        "poll_interval": 0,
    }


def parameters(number=1, *, restored_value=""):
    return {
        "credential": f"synthetic-parameter-key-{number}",
        "nested": {"token": f"synthetic-nested-key-{number}"},
        "restored_value": restored_value,
    }


@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.req("SP-GEVANNI-112")
def test_parameter_credentials_are_removed_from_results_json_and_each_notice():
    """Successive results and notices omit parameter and provider credentials."""

    async def exercise():
        async with Session(EchoProvider, **session_options()) as session:
            for number in (1, 2):
                values = parameters(number)
                job = Job(app_id="secret-model", parameters=values)
                settled = SecretParameters.model_validate(values) if number == 2 else None
                events = []
                result = await session.run(job, parameters=settled, on_event=events.append)
                expected = {
                    "credential": "[REDACTED]",
                    "nested": "[REDACTED]",
                    "restored": "",
                    "known": "[REDACTED]",
                    "configured": "[REDACTED]",
                    "constructor": "[REDACTED]",
                    "ordinary": 42,
                    "refreshed": "[REDACTED]",
                }
                assert {key: result.metadata[key] for key in expected} == expected
                payload = json.loads(result.artifacts[0].data)
                assert payload == expected
                assert [event.kind for event in events] == ["accepted", "submitted", "finished"]
                for event in events:
                    assert event.job.parameters["credential"] == "[REDACTED]"
                    assert event.job.parameters["nested"]["token"] == "[REDACTED]"
                    assert event.result.metadata["credential"] == "[REDACTED]"
                    assert event.result.metadata["nested"] == "[REDACTED]"
                assert job.parameters == values
                if settled is not None:
                    assert settled.credential == values["credential"]
                snapshot = session.secrets
                snapshot.clear()
                assert values["credential"] in session.secrets
                assert "synthetic-refreshed-key" in session.secrets

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.req("SP-GEVANNI-67")
def test_parameter_credentials_are_removed_from_failed_notices_and_exceptions():
    """An accepted failure preserves its reference while hiding parameter credentials in notices."""

    class FailingProvider(EchoProvider):
        async def fetch(self, reference):
            raise ValueError(json.dumps(self.payload))

    async def exercise():
        values = parameters()
        events = []
        async with Session(FailingProvider, **session_options()) as session:
            with pytest.raises(AcceptedInteractionError) as caught:
                await session.run(
                    Job(app_id="secret-model", parameters=values), on_event=events.append
                )
        error = caught.value
        assert error.reference.request_id == "accepted"
        assert events[-1].kind == "finished"
        assert isinstance(events[-1].error, AcceptedInteractionError)
        for secret in (values["credential"], values["nested"]["token"]):
            assert secret not in repr(vars(error))
            assert secret not in repr(vars(events[-1].error))
            assert secret not in repr(events[-1].result.metadata)
            assert secret not in repr(events[-1].job.parameters)
        assert "[REDACTED]" in str(error.cause)
        assert "[REDACTED]" in str(events[-1].error.cause)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-102")
def test_restored_unit_credentials_are_removed_before_returning_provider_json(tmp_path):
    """A credential restored from unit context stays hidden even without a model declaration."""
    from gevanni.server import GenerationUnit
    from gevanni.server import Job as ServerJob
    from gevanni.server import Session as ServerSession

    async def exercise():
        values = parameters(restored_value="synthetic-unit-context-key")
        job = ServerJob.from_mapping(
            {"app_id": "secret-model", "parameters": values}, base_dir=tmp_path
        )
        async with ServerSession(EchoProvider, **session_options()) as session:
            unit = session.expand(job).units[0]
            content = unit.to_json(secrets={values["restored_value"]})
            assert values["restored_value"] not in content
            loaded = GenerationUnit.from_json(
                content, base_dir=tmp_path, context={"parameters": values}
            )
            result = await session.run_unit(loaded)
        assert result.metadata["restored"] == "[REDACTED]"
        assert json.loads(result.artifacts[0].data)["restored"] == "[REDACTED]"
        assert result.status == "completed"
        assert result.iteration == 1

    asyncio.run(exercise())
