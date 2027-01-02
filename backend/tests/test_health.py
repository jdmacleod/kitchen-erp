from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from app.api import health as health_api
from app.core import build_identity
from app.core.config import DEV_VERSION, UNKNOWN_COMMIT, Settings, get_settings, is_dev_build
from app.schemas.health import Check
from app.services import health as health_service


@pytest.fixture(params=["up", "down"])
def model_server(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """The model server's state, set by the test rather than inherited from the host.

    With Ollama running, as Phase 2 ingest expects, the real probe says ok; on CI
    or a laptop without it, degraded. Each test runs both ways instead of
    passing only in whichever state the machine happens to be in (#32).
    """
    up = request.param == "up"

    async def probe() -> Check:
        if up:
            return Check(status="ok", detail={"model": "stub", "model_present": True})
        return Check(status="degraded", detail={"error": "ConnectError", "model": "stub"})

    monkeypatch.setattr(health_service, "check_model_server", probe)
    return request.param


async def test_health_public_is_status_only(client: httpx.AsyncClient, model_server: str):
    r = await client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"status"}
    # An unreachable model server leaves the deployment healthy but degraded.
    assert body["status"] == ("ok" if model_server == "up" else "degraded")


async def test_health_details_when_authenticated(
    admin_client: httpx.AsyncClient, model_server: str
):
    r = await admin_client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    checks = body["checks"]
    assert checks["database"]["status"] == "ok"
    assert checks["migrations"]["status"] == "ok"
    assert checks["migrations"]["detail"]["current"] == checks["migrations"]["detail"]["expected"]
    expected = "ok" if model_server == "up" else "degraded"
    assert checks["model_server"]["status"] == expected
    assert checks["ingest_queue"]["status"] == "ok"
    assert checks["ingest_queue"]["detail"]["depth"] == 0
    assert body["status"] == expected


async def test_health_public_hides_the_build_identity(client: httpx.AsyncClient):
    """The sha names the exact commit whose vulnerabilities apply.

    `test_health_public_is_status_only` above is the standing guard on the whole
    anonymous shape. This one says why the build fields in particular must not
    appear there, so a later change cannot relax the guard without reading the
    reason.
    """
    body = (await client.get("/api/v1/health")).json()
    assert "version" not in body
    assert "commit" not in body
    assert "is_dev" not in body
    assert "server_address" not in body


async def test_health_reports_the_build_identity_when_authenticated(
    admin_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    # Pinned to the sentinels: `make up` bakes real args into the image, and this
    # test is about a build that honestly does not know (#32).
    monkeypatch.setattr(build_identity, "RECORD_DIR", tmp_path)
    monkeypatch.setattr(
        health_api,
        "get_settings",
        lambda: get_settings().model_copy(
            update={"build_version": DEV_VERSION, "build_commit": UNKNOWN_COMMIT}
        ),
    )
    body = (await admin_client.get("/api/v1/health")).json()
    assert body["version"] == DEV_VERSION
    assert body["commit"] == UNKNOWN_COMMIT
    assert body["is_dev"] is True


async def test_health_reports_a_release_build_as_not_dev(
    admin_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        health_api,
        "get_settings",
        lambda: get_settings().model_copy(
            update={"build_version": "v0.2.0", "build_commit": "a1b2c3d"}
        ),
    )
    body = (await admin_client.get("/api/v1/health")).json()
    assert body["version"] == "v0.2.0"
    assert body["commit"] == "a1b2c3d"
    assert body["is_dev"] is False


async def test_an_untagged_build_is_still_a_dev_cut(
    admin_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    """The state this repository is actually in: real args, no tag.

    `git describe --tags --always --dirty` falls back to the sha here, so neither
    sentinel survives and a sentinel-only check would have called this a release.
    Caught by looking at the rendered sidebar, which showed no dev badge on a
    dirty working tree.
    """
    monkeypatch.setattr(
        health_api,
        "get_settings",
        lambda: get_settings().model_copy(
            update={"build_version": "4b4d8fc-dirty", "build_commit": "4b4d8fc"}
        ),
    )
    body = (await admin_client.get("/api/v1/health")).json()
    assert body["version"] == "4b4d8fc-dirty"
    assert body["is_dev"] is True


@pytest.mark.parametrize(
    ("version", "commit", "expected"),
    [
        # A clean tag on a clean tree is the only release.
        ("v0.2.0", "a1b2c3d", False),
        ("0.2.0", "a1b2c3d", False),  # tags need not start with v
        # Everything `git describe` says to explain why this is not that tag.
        ("v0.2.0-dirty", "a1b2c3d", True),
        ("v0.2.0-5-gabc1234", "abc1234", True),
        ("v0.2.0-5-gabc1234-dirty", "abc1234", True),
        # `--always` fell back to the sha: the repository has no tags at all.
        ("4b4d8fc", "4b4d8fc", True),
        ("4b4d8fc-dirty", "4b4d8fc", True),
        # Built without the args.
        (DEV_VERSION, UNKNOWN_COMMIT, True),
        (DEV_VERSION, "a1b2c3d", True),
        ("v0.2.0", UNKNOWN_COMMIT, True),
    ],
)
def test_only_a_clean_tag_counts_as_a_release(version: str, commit: str, expected: bool):
    assert is_dev_build(version, commit) is expected


def test_settings_default_to_the_sentinels(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("BUILD_VERSION", raising=False)
    monkeypatch.delenv("BUILD_COMMIT", raising=False)
    settings = Settings(_env_file=None, database_url="x", migration_database_url="y")
    assert settings.build_version == DEV_VERSION
    assert settings.build_commit == UNKNOWN_COMMIT


def test_settings_take_the_build_args_from_the_environment(monkeypatch: pytest.MonkeyPatch):
    """The Dockerfile promotes both ARGs to ENV; this is the half that reads them."""
    monkeypatch.setenv("BUILD_VERSION", "v0.2.0-5-gabc1234")
    monkeypatch.setenv("BUILD_COMMIT", "abc1234")
    settings = Settings(_env_file=None, database_url="x", migration_database_url="y")
    assert settings.build_version == "v0.2.0-5-gabc1234"
    assert settings.build_commit == "abc1234"


# --- features: which navigation sections exist (docs/spec/09, UI-2.2, D11) --------


async def test_health_lists_the_migrated_sections_when_authenticated(
    admin_client: httpx.AsyncClient,
):
    body = (await admin_client.get("/api/v1/health")).json()
    assert body["features"] == ["catalog", "cook", "plan", "shop"]


async def test_health_public_hides_the_features(client: httpx.AsyncClient):
    assert "features" not in (await client.get("/api/v1/health")).json()


async def test_features_follow_the_database_revision_not_the_build():
    from app.services.health import features

    assert features("0002") == []
    assert features("0004") == ["catalog"]
    assert features("0007") == ["catalog", "shop"]
    assert features("0042") == ["catalog", "cook", "shop"]
    assert features("0050") == ["catalog", "cook", "plan", "shop"]
    # No revision, or one this build does not know: nothing rather than a guess.
    assert features(None) == []
    assert features("9999") == []


async def test_features_survive_a_failing_health_check(
    admin_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    """The navigation needs the list most when something is wrong (D11)."""
    from app.services import health as health_service

    async def db_down(db):
        return health_service.Check(status="failed", detail={"error": "OperationalError"})

    monkeypatch.setattr(health_service, "check_database", db_down)
    r = await admin_client.get("/api/v1/health")
    assert r.status_code == 503
    assert r.json()["features"] == ["catalog", "cook", "plan", "shop"]


def test_migration_scripts_are_read_once():
    from app.services.health import _scripts

    assert _scripts() is _scripts()


async def lookup_helper(admin_client: httpx.AsyncClient) -> dict:
    r = await admin_client.get("/api/v1/health")
    return r.json()["checks"]["lookup_helper"]


async def test_the_lookup_helper_is_fine_when_not_set_up(admin_client: httpx.AsyncClient):
    check = await lookup_helper(admin_client)
    assert (check["status"], check["summary"]) == ("ok", "not set up")


async def test_the_lookup_helper_says_when_it_last_checked_in(
    admin_client: httpx.AsyncClient, owner_conn
):
    from tests.test_scopes import token

    helper = await token(admin_client, "products:read", "products:suggest")
    check = await lookup_helper(admin_client)
    assert (check["status"], check["summary"]) == ("degraded", "never checked in")

    # The helper asks for work with its token alone (no session), and the check reads it.
    from app.main import app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        r = await c.get("/api/v1/lookup-requests", headers=helper)
    assert r.status_code == 200, r.text
    check = await lookup_helper(admin_client)
    assert check["status"] == "ok" and check["summary"].startswith("checked in"), check

    await owner_conn.execute("UPDATE api_token SET last_used_at = now() - interval '3 hours'")
    check = await lookup_helper(admin_client)
    assert (check["status"], check["summary"]) == ("degraded", "last checked in 3 h ago")


async def test_the_model_server_line_names_its_address():
    """System shows where the model server is, so a person can check that host (#14)."""
    address = health_service.model_server_address
    assert await address("http://192.0.2.10:11434") == "192.0.2.10:11434"
    assert await address("http://192.0.2.10:11434/") == "192.0.2.10:11434"
    assert await address("https://192.0.2.10") == "192.0.2.10:443"
    assert await address("http://[2001:db8::5]:11434") == "[2001:db8::5]:11434"


async def test_the_model_server_address_never_shows_credentials():
    shown = await health_service.model_server_address("http://kerp:s3cret@ollama.invalid:11434")
    assert shown == "ollama.invalid:11434"


async def test_a_named_model_server_shows_the_address_it_resolves_to():
    assert await health_service.model_server_address("http://localhost:11434") in {
        "localhost:11434 (127.0.0.1)",
        "localhost:11434 (::1, 127.0.0.1)",
        "localhost:11434 (127.0.0.1, ::1)",
        "localhost:11434 (::1)",
    }


async def test_an_unresolvable_model_server_keeps_its_name():
    shown = await health_service.model_server_address("http://no-such-host.invalid:11434")
    assert shown == "no-such-host.invalid:11434"


async def test_a_hostname_the_lookup_refuses_keeps_its_name():
    """A label over 63 characters makes getaddrinfo raise UnicodeError (#548 review)."""
    host = "a" * 64 + ".invalid"
    assert await health_service.model_server_address(f"http://{host}:11434") == f"{host}:11434"


async def test_a_hostname_the_lookup_refuses_leaves_health_answering(
    admin_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(get_settings(), "ollama_base_url", "http://" + "a" * 64 + ".invalid:11434")
    r = await admin_client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["checks"]["model_server"]["status"] == "degraded"


async def test_a_malformed_model_server_url_has_no_line():
    assert await health_service.model_server_address("not a url") is None


async def test_disk_check_says_not_set_up_without_a_receipts_disk(
    admin_client: httpx.AsyncClient, tmp_path, monkeypatch
):
    """No /data mounted is a test run or a bare checkout, not a disk to warn about.

    This is the case CI itself is in: RECEIPTS_PATH defaults to /data/receipts,
    which does not exist on the runner. Reporting degraded there would make
    /health amber on every build and teach everyone to ignore amber. The path is
    set here rather than relying on the runner's, so the test says what it means
    on any machine.
    """
    monkeypatch.setattr(get_settings(), "receipts_path", str(tmp_path / "never-mounted"))
    r = await admin_client.get("/api/v1/health")
    assert r.status_code == 200
    disk = r.json()["checks"]["disk"]
    assert disk["status"] == "ok"
    assert disk["summary"] == "not set up"
    assert disk["detail"]["configured"] is False


async def test_disk_check_reports_free_space_when_the_receipts_disk_is_there(
    admin_client: httpx.AsyncClient, tmp_path, monkeypatch
):
    """With a receipts path, the summary names the free space and the database size."""
    monkeypatch.setattr(get_settings(), "receipts_path", str(tmp_path))
    monkeypatch.setattr(get_settings(), "disk_warn_gb", 0)  # never amber on a test machine
    r = await admin_client.get("/api/v1/health")
    disk = r.json()["checks"]["disk"]
    assert disk["status"] == "ok"
    assert "free on the receipts disk" in disk["summary"]
    assert disk["detail"]["free_bytes"] > 0


async def test_disk_check_turns_amber_under_the_threshold(
    admin_client: httpx.AsyncClient, tmp_path, monkeypatch
):
    """Below DISK_WARN_GB it degrades and says what to do; it never fails."""
    monkeypatch.setattr(get_settings(), "receipts_path", str(tmp_path))
    # Larger than any disk a test runs on, so the threshold is certainly crossed.
    monkeypatch.setattr(get_settings(), "disk_warn_gb", 1_000_000)
    r = await admin_client.get("/api/v1/health")
    # Still 200: a degraded optional check must not turn /health into a 503.
    assert r.status_code == 200
    disk = r.json()["checks"]["disk"]
    assert disk["status"] == "degraded"
    assert "free space, or lower DISK_WARN_GB" in disk["summary"]


async def test_backup_check_says_not_set_up_when_disabled(admin_client: httpx.AsyncClient):
    """Backups off is a choice, not a fault: ok, and nobody is waiting on anything."""
    r = await admin_client.get("/api/v1/health")
    backup = r.json()["checks"]["backup"]
    assert backup["status"] == "ok"
    assert backup["summary"] == "not set up"
    assert backup["detail"]["configured"] is False


async def _backup_row(owner_conn, *, kind, status, code, finished, path=None, counts=None):
    """Insert a backup_run row directly: the table is append-only to the app role."""
    await owner_conn.execute(
        "INSERT INTO backup_run (id, kind, started_at, finished_at, status, code, path, counts) "
        "VALUES (gen_random_uuid(), $1, $2, $2, $3, $4, $5, $6::jsonb)",
        kind,
        finished,
        status,
        code,
        path,
        counts,
    )


@pytest.mark.parametrize(
    ("counts", "said"),
    [
        (
            '{"held": {"nightly": 7, "monthly": 3, "oldest": "2026-09-30"}}',
            "; 7 nightly and 3 monthly kept, oldest 2026-09-30",
        ),
        (
            '{"held": {"nightly": 2, "monthly": 0, "oldest": "2026-12-30"}}',
            "; 2 nightly kept, oldest 2026-12-30",
        ),
        ('{"purchase": 4}', ""),  # a run from before this was recorded
    ],
)
async def test_the_backup_check_says_what_the_drive_holds(
    admin_client: httpx.AsyncClient, owner_conn, monkeypatch, counts, said
):
    monkeypatch.setattr(get_settings(), "backup_enabled", True)
    await _backup_row(
        owner_conn,
        kind="backup",
        status="ok",
        code="ok",
        finished=datetime.now(UTC) - timedelta(hours=3),
        counts=counts,
    )
    backup = (await admin_client.get("/api/v1/health")).json()["checks"]["backup"]
    assert backup["status"] == "ok"
    assert backup["summary"] == f"last backup 3 h ago{said}"


async def test_one_missed_night_behind_a_fresh_backup_stays_ok(
    admin_client: httpx.AsyncClient, owner_conn, monkeypatch
):
    """The drive was out for a night; last night's backup is still recent (H1)."""
    monkeypatch.setattr(get_settings(), "backup_enabled", True)
    now = datetime.now(UTC)
    await _backup_row(
        owner_conn, kind="backup", status="ok", code="ok", finished=now - timedelta(hours=20)
    )
    await _backup_row(
        owner_conn,
        kind="backup",
        status="failed",
        code="target_missing",
        finished=now - timedelta(hours=2),
    )
    backup = (await admin_client.get("/api/v1/health")).json()["checks"]["backup"]
    assert backup["status"] == "ok"
    assert "drive not mounted last night" in backup["summary"]


async def test_a_drive_left_out_stops_being_last_night(
    admin_client: httpx.AsyncClient, owner_conn, monkeypatch
):
    """The grace must expire.

    The service cannot start again while the drive is away, so no further rows
    arrive after the one `target_missing`. Without an age limit on the good
    backup behind it, the check would say "drive not mounted last night" for as
    long as the drive stayed out -- silent for exactly the weeks this feature
    exists to make noisy.
    """
    monkeypatch.setattr(get_settings(), "backup_enabled", True)
    now = datetime.now(UTC)
    await _backup_row(
        owner_conn, kind="backup", status="ok", code="ok", finished=now - timedelta(days=9)
    )
    await _backup_row(
        owner_conn,
        kind="backup",
        status="failed",
        code="target_missing",
        # Under 36 h after the good one, so the "one missed night" shape holds...
        finished=now - timedelta(days=9) + timedelta(hours=20),
    )
    backup = (await admin_client.get("/api/v1/health")).json()["checks"]["backup"]
    # ...but nine days on, it is not last night any more.
    assert backup["status"] == "degraded"
    assert "drive not mounted last night" not in backup["summary"]


async def test_two_missed_nights_in_a_row_degrade(
    admin_client: httpx.AsyncClient, owner_conn, monkeypatch
):
    """An ok row resets the count; two target_missing in a row do not (H1).

    The summary also has to name the real age. The check reads the two newest
    rows to decide, and after two missed nights the last good backup is not among
    them -- found by the two newest alone it would read "no backup yet" while a
    perfectly good one sat three days back.
    """
    monkeypatch.setattr(get_settings(), "backup_enabled", True)
    now = datetime.now(UTC)
    await _backup_row(
        owner_conn, kind="backup", status="ok", code="ok", finished=now - timedelta(days=9)
    )
    await _backup_row(
        owner_conn,
        kind="backup",
        status="failed",
        code="target_missing",
        finished=now - timedelta(hours=26),
    )
    await _backup_row(
        owner_conn,
        kind="backup",
        status="failed",
        code="target_missing",
        finished=now - timedelta(hours=2),
    )
    backup = (await admin_client.get("/api/v1/health")).json()["checks"]["backup"]
    assert backup["status"] == "degraded"
    assert "no backup for 9 days" in backup["summary"]


@pytest.mark.parametrize("address", ["http://192.168.1.20:8080", ""])
async def test_health_says_how_a_phone_reaches_the_server(
    admin_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, address: str
):
    monkeypatch.setattr(get_settings(), "server_address", address)
    body = (await admin_client.get("/api/v1/health")).json()
    assert body.get("server_address") == (address or None)
