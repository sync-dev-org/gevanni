"""Service settings persist separately from job records and the active content store."""

import hashlib
import io

import pytest
from digestore import Store

from gevanni.core import ProviderRegistry
from gevanni.server import create_app
from gevanni.server.store import JobStore

TestClient = pytest.importorskip("fastapi.testclient").TestClient


def app(root, **options):
    return create_app(root, registry=ProviderRegistry(), **options)


@pytest.mark.req("SP-GEVANNI-139")
@pytest.mark.req("SP-GEVANNI-107")
def test_settings_persist_partial_updates_and_can_be_unset(tmp_path):
    """Saved settings survive restart; omitted fields remain and null restores defaults."""
    root = tmp_path / "root"
    saved = tmp_path / "shared" / "new-store"
    with TestClient(app(root)) as client:
        initial = client.get("/api/settings")
        assert initial.status_code == 200
        assert initial.json() == {
            "language": None,
            "store_dir": {"saved": None, "active": str(root / "store"), "source": "default"},
        }
        response = client.put("/api/settings", json={"language": "en", "store_dir": str(saved)})
        assert response.status_code == 200
        assert response.json() == {
            "language": "en",
            "store_dir": {"saved": str(saved), "active": str(root / "store"), "source": "default"},
        }
        assert not saved.exists()
        changed = client.put("/api/settings", json={"language": "future-language"})
        assert changed.json() == {**response.json(), "language": "future-language"}
        assert client.put("/api/settings", json={}).json() == changed.json()

    with TestClient(app(root)) as client:
        expected = {
            "language": "future-language",
            "store_dir": {"saved": str(saved), "active": str(saved), "source": "settings"},
        }
        assert client.get("/api/settings").json() == expected
        uploaded = client.post("/api/uploads", files={"file": ("input.txt", b"new content")})
        assert uploaded.status_code == 201
        assert Store(saved).exists(hashlib.sha256(b"new content").hexdigest())
        cleared = client.put("/api/settings", json={"store_dir": None})
        assert cleared.status_code == 200
        assert cleared.json() == {**expected, "store_dir": {**expected["store_dir"], "saved": None}}
        assert client.put("/api/settings", json={"language": None}).json()["language"] is None

    with TestClient(app(root)) as client:
        assert client.get("/api/settings").json() == initial.json()
        assert Store(saved).exists(hashlib.sha256(b"new content").hexdigest())


@pytest.mark.req("SP-GEVANNI-139")
@pytest.mark.req("SP-GEVANNI-107")
@pytest.mark.parametrize("path_form", ["trailing_slash", "dot_component", "symlink"])
def test_saved_store_path_matches_the_active_store_after_restart(tmp_path, path_form):
    """Equivalent absolute paths are saved as the same path used after service restart."""
    root = tmp_path / "root"
    saved = tmp_path / "shared" / "new-store"
    saved.parent.mkdir()
    if path_form == "trailing_slash":
        submitted = f"{saved}/"
    elif path_form == "dot_component":
        submitted = f"{saved.parent}/./{saved.name}"
    else:
        alias = tmp_path / "store-link"
        alias.symlink_to(saved.parent, target_is_directory=True)
        submitted = str(alias / saved.name)

    with TestClient(app(root)) as client:
        response = client.put("/api/settings", json={"store_dir": submitted})
        assert response.status_code == 200
        assert response.json()["store_dir"] == {
            "saved": str(saved),
            "active": str(root / "store"),
            "source": "default",
        }
        assert client.get("/api/settings").json() == response.json()
        assert not saved.exists()

    with TestClient(app(root)) as client:
        assert client.get("/api/settings").json()["store_dir"] == {
            "saved": str(saved),
            "active": str(saved),
            "source": "settings",
        }


@pytest.mark.req("SP-GEVANNI-139")
@pytest.mark.req("SP-GEVANNI-107")
def test_existing_saved_store_path_is_returned_without_rewriting(tmp_path):
    """Previously saved paths remain unchanged when read or when only language is updated."""
    root = tmp_path / "root"
    saved = tmp_path / "shared" / "store"
    legacy = f"{saved.parent}/./{saved.name}/"
    records = JobStore(root)
    records.save_settings({"store_dir": legacy})

    with TestClient(app(root)) as client:
        expected = {"saved": legacy, "active": str(saved), "source": "settings"}
        assert client.get("/api/settings").json()["store_dir"] == expected
        response = client.put("/api/settings", json={"language": "en"})
        assert response.status_code == 200
        assert response.json()["store_dir"] == expected

    assert records.read_settings()["store_dir"] == legacy


@pytest.mark.req("SP-GEVANNI-139")
@pytest.mark.parametrize(
    "invalid",
    [
        {"store_dir": "relative/store"},
        {"store_dir": "../outside"},
        {"store_dir": ""},
        {"store_dir": 42},
        {"store_dir": False},
        {"store_dir": []},
        {"store_dir": {}},
        {"language": ""},
        {"language": 42},
        {"language": False},
        {"language": []},
        {"language": {}},
    ],
)
def test_invalid_settings_leave_both_saved_values_intact(tmp_path, invalid):
    """Invalid paths and language types reject the whole update before either setting changes."""
    with TestClient(app(tmp_path)) as client:
        before = client.put(
            "/api/settings", json={"language": "en", "store_dir": str(tmp_path / "saved")}
        )
        assert before.status_code == 200
        rejected = client.put(
            "/api/settings",
            json={"language": "changed", "store_dir": str(tmp_path / "changed"), **invalid},
        )
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["error"]["type"] == "request_validation"
        assert client.get("/api/settings").json() == before.json()
    with TestClient(app(tmp_path)) as client:
        value = client.get("/api/settings").json()
        assert value["language"] == "en"
        assert value["store_dir"]["saved"] == str(tmp_path / "saved")


@pytest.mark.req("SP-GEVANNI-139")
@pytest.mark.req("SP-GEVANNI-120")
@pytest.mark.parametrize("origin", ["https://unrelated.test", "null"])
def test_settings_updates_follow_the_service_origin_rule(tmp_path, origin):
    """Foreign and opaque origins cannot save settings; local clients can read and update them."""
    with TestClient(app(tmp_path)) as client:
        before = client.get("/api/settings").json()
        headers = {"Origin": origin}
        assert client.get("/api/settings", headers=headers).json() == before
        rejected = client.put("/api/settings", json={"language": "rejected"}, headers=headers)
        assert rejected.status_code == 403
        assert client.get("/api/settings").json() == before
        for language, headers in [("en", {}), ("other", {"Origin": "http://testserver"})]:
            accepted = client.put("/api/settings", json={"language": language}, headers=headers)
            assert accepted.status_code == 200
            assert accepted.json()["language"] == language


@pytest.mark.req("SP-GEVANNI-139")
@pytest.mark.req("SP-GEVANNI-107")
@pytest.mark.req("SP-GEVANNI-87")
def test_existing_job_database_and_bytes_stay_intact_when_the_store_changes(tmp_path):
    """Existing history stays unchanged; restart uses only the saved store without copying bytes."""
    root = tmp_path / "root"
    old_store = Store(root / "store")
    content = b"existing artifact and input"
    stored = old_store.put(io.BytesIO(content))
    record = {
        "id": "existing",
        "accepted_at": "2026-12-04T00:00:00+09:00",
        "provider": "gemini",
        "job": {"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "bird"}},
        "cancel_requested": False,
        "tasks": [
            {
                "number": 1,
                "label": None,
                "parameters": {"prompt": "bird"},
                "status": "completed",
                "attempts": [],
                "provider_result": None,
                "error": None,
                "cancellation": None,
                "helper_warnings": [],
                "artifacts": [
                    {
                        "number": 1,
                        "digest": f"sha256:{stored.sha256}",
                        "size_bytes": stored.size,
                        "mime_type": "text/plain",
                        "extension_hint": ".txt",
                    }
                ],
            }
        ],
    }
    records = JobStore(root)
    records.write(record)
    with records.connection() as db:
        db.execute("DROP TABLE IF EXISTS settings")
        tables = ("jobs", "tasks", "artifacts")
        before_rows = {table: db.execute(f"SELECT * FROM {table}").fetchall() for table in tables}
    saved = tmp_path / "new-store"
    with TestClient(app(root)) as client:
        settings = client.get("/api/settings")
        assert settings.status_code == 200
        assert settings.json()["language"] is None
        history = client.get("/api/jobs").json()
        snapshot = client.get("/api/jobs/existing").json()
        artifact_url = snapshot["tasks"][0]["artifacts"][0]["url"]
        assert client.get(artifact_url).content == content
        updated = client.put("/api/settings", json={"language": "en", "store_dir": str(saved)})
        assert updated.status_code == 200
        assert updated.json()["store_dir"]["active"] == str(root / "store")
        assert client.get(artifact_url).content == content
        assert client.get("/api/jobs").json() == history
        assert not saved.exists()

    with TestClient(app(root)) as client:
        assert client.get("/api/settings").json()["store_dir"] == {
            "saved": str(saved),
            "active": str(saved),
            "source": "settings",
        }
        assert client.get("/api/jobs").json() == history
        assert client.get("/api/jobs/existing").json() == snapshot
        assert client.get(artifact_url).status_code == 404
        assert not Store(saved).exists(stored.sha256)
        uploaded = client.post("/api/uploads", files={"file": ("new.txt", b"only new")})
        assert uploaded.status_code == 201
        new_key = hashlib.sha256(b"only new").hexdigest()
        assert Store(saved).exists(new_key)
        assert not old_store.exists(new_key)
    with old_store.open(stored.sha256) as source:
        assert source.read() == content
    with records.connection() as db:
        assert {
            table: db.execute(f"SELECT * FROM {table}").fetchall() for table in tables
        } == before_rows


@pytest.mark.req("SP-GEVANNI-107")
@pytest.mark.req("SP-GEVANNI-139")
def test_explicit_store_option_overrides_saved_settings_without_replacing_them(tmp_path):
    """The option selects the active store while edits remain saved for a later optionless start."""
    root = tmp_path / "root"
    saved, option, later = (tmp_path / name for name in ("saved", "option", "later"))
    with TestClient(app(root)) as client:
        assert client.put("/api/settings", json={"store_dir": str(saved)}).status_code == 200
    with TestClient(app(root, store_dir=option)) as client:
        before = client.get("/api/settings").json()
        assert before["store_dir"] == {
            "saved": str(saved),
            "active": str(option),
            "source": "option",
        }
        updated = client.put("/api/settings", json={"store_dir": str(later)})
        assert updated.json()["store_dir"] == {
            "saved": str(later),
            "active": str(option),
            "source": "option",
        }
        assert not saved.exists() and not later.exists()
    with TestClient(app(root)) as client:
        assert client.get("/api/settings").json()["store_dir"] == {
            "saved": str(later),
            "active": str(later),
            "source": "settings",
        }
