"""Configuration from environment variables. Every variable is documented in .env.example."""

from __future__ import annotations

import re
from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.catalog import cpi_areas
from app.services import travel_tables

# Build identity sentinels. An image built without the args genuinely does not
# know what it is, so it says so rather than guessing. Named here because three
# places compare against them: the defaults below, the `is_dev` derivation in the
# health router, and `kerp --version`.
DEV_VERSION = "dev"
UNKNOWN_COMMIT = "unknown"

# `git describe` appends this when HEAD is not the tag itself: `v1.2.3-5-gabc1234`
# is five commits past v1.2.3.
_COMMITS_PAST_THE_TAG = re.compile(r"-\d+-g[0-9a-f]+$")


def is_dev_build(version: str, commit: str) -> bool:
    """True for anything that is not a clean, tagged release.

    `git describe --tags --always --dirty` returns a bare tag name only when HEAD
    is exactly that tag on a clean tree. Every other output says why it is not a
    release: `-dirty` for uncommitted changes, `-5-gabc1234` for commits since the
    tag, and the abbreviated sha itself when `--always` fell back because no tag
    exists at all. That last case is the one this repository is in today, and
    checking only the sentinels would have called it a release.

    Decided here rather than in the frontend so the rule lives in one language
    instead of being re-derived against the sentinels in TypeScript.
    """
    if version == DEV_VERSION or commit == UNKNOWN_COMMIT:
        return True  # built without the args; the image does not know what it is
    if version.endswith("-dirty") or _COMMITS_PAST_THE_TAG.search(version):
        return True
    return version.startswith(commit)  # `--always` fallback: there is no tag


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    migration_database_url: str

    # Baked into the image by `make up` and by CI, not read from `.env`: these are
    # build-time inputs to `docker build`, not runtime configuration. Compose has no
    # command substitution, so a bare `docker compose up --build` leaves the
    # defaults in place, and app/core/build_identity.py fills in the commit.
    build_version: str = DEV_VERSION
    build_commit: str = UNKNOWN_COMMIT

    # How other devices at home reach the web app, one or several with spaces between.
    # `make up` finds them (tools/server_address.py), since a container can't see the
    # host's network.
    server_address: str = ""

    @property
    def server_addresses(self) -> list[str]:
        return self.server_address.split()

    ollama_base_url: str = "http://host.docker.internal:11434"
    # The one text model: receipts, naming, the product ranker, product reading.
    # qwen2.5:14b read receipt transcripts best in the reading benchmark (04, 2O);
    # before a deployment switches, the opt-in llm suite runs every use against it.
    llm_model: str = "qwen2.5:14b"
    # Whether the text model reasons before it answers. Empty sends nothing and
    # leaves it to the model; "false" stops a model that would otherwise reason
    # past the timeout (gemma4 on receipt text). "true" and the levels go only to
    # models that say they can think: Ollama refuses them for any other model.
    # Vision calls always send false.
    llm_think: Literal["", "false", "true", "low", "medium", "high"] = ""
    # A local vision model that reads product photos (04, 2L), the setting vision
    # receipt reading will use (2J). Empty: photos are read by Tesseract and the
    # text model instead.
    vision_model: str = ""
    # The transcriber the "vision" OCR adapter asks to read a receipt image as text
    # (04, 2O). A transcriber, not a structured reader: asked for JSON it returns
    # nothing usable, so it is not VISION_MODEL. Used only when OCR_ADAPTERS names
    # "vision".
    ocr_vision_model: str = "glm-ocr"
    ocr_vision_timeout_seconds: float = 300.0
    # Ingest (Phase 2C). OCR adapters are tried in order; `client` uses text sent
    # with the upload, `tesseract` runs the binary in the worker image. As an
    # environment variable this is a JSON list: OCR_ADAPTERS='["client","tesseract"]'.
    ocr_adapters: list[str] = ["client", "tesseract"]
    # Retailer adapters for captured pages, as "module:function", imported from
    # plugins_path (04, 2M). Empty by default: generic extraction only.
    product_adapters: list[str] = []
    plugins_path: str = "/plugins"
    # Queue every unknown scanned barcode for the products helper (04, 2N); off by
    # default, so only what a person asks about is handed out.
    products_autoqueue_gtins: bool = False
    # While a products helper token exists, queue a page request for each active
    # listing this often, so the helper can report changed posted prices (2N).
    # 0 turns scheduled refreshes off.
    listing_refresh_days: int = 7
    # Weekly flyers (18, 2U): an offer is relevant when its name and something the
    # kitchen bought in the last FLYER_RELEVANCE_DAYS, a recipe calls for, its list
    # holds, or a watched ingredient appear within one another at least this closely
    # (pg_trgm word similarity, 0 to 1).
    flyer_relevance_threshold: Decimal = Decimal("0.6")
    flyer_relevance_days: int = 365
    tesseract_command: str = "tesseract"
    receipt_max_bytes: int = 32 * 1024 * 1024
    ingest_max_attempts: int = 5
    ingest_backoff_base_seconds: float = 5.0
    ingest_backoff_factor: float = 4.0
    ingest_backoff_max_seconds: float = 300.0  # cap while the model server is unreachable
    ingest_location_radius_m: int = 300
    llm_max_retries: int = 2  # extra attempts when model output fails schema validation
    llm_timeout_seconds: float = 120.0
    # Reaching the model server is bounded apart from the answer: an unreachable
    # host reports in seconds, not after a whole generation budget (#34).
    llm_connect_timeout_seconds: float = 5.0
    # The lines stage's budget grows with the receipt: llm_timeout_seconds plus
    # this per line of receipt text. 25 item lines took 94.6 s against a flat 120.
    llm_lines_seconds_per_line: float = 3.0
    # Ask the local model about unnamed rows as soon as the naming pass opens,
    # rather than on a button press (#387). Off by default: it loads the model.
    naming_auto_suggest: bool = False
    enable_overpass: bool = False
    # Overpass servers to ask, in order, comma-separated: a busy or silent one
    # gives way to the next. Each is a third party that receives the pin.
    overpass_urls: str = "https://overpass-api.de/api/interpreter"
    enable_nominatim: bool = False
    # The Consumer Price Index beside the price changes (20, 2Y-2). When on, the US
    # figures are asked of BLS, and CPI_AREA's, a code from app.catalog.cpi_areas.
    enable_cpi: bool = False
    cpi_area: str = ""

    tiles_path: str = "/data/tiles"
    receipts_path: str = "/data/receipts"
    # Product photos (03, 1I): originals/ and masks/ are kept and backed up;
    # derived/ is rebuildable with `kerp images rebuild`.
    media_path: str = "/data/media"
    recipes_path: str = "/data/recipes"  # read-only mount of the cooklang-recipes checkout
    vocabulary_reports_path: str = "/data/vocabulary"  # `kerp recipes vocabulary` reports
    # How often the idle worker scans the mount for changed .cook files (07, 3A),
    # and how long a file must have been unmodified before it is read: a bind
    # mount under Docker on macOS can report modification times late.
    recipes_scan_seconds: int = 30
    recipes_settle_seconds: int = 2
    # Recipe ingredient names that never need an ingredient or a price (07, 3C):
    # a line naming one is negligible and is never asked about. Compared after
    # the 1G normalizer, so "Salt" and "salt" are the same entry. As an
    # environment variable this is a JSON list, like OCR_ADAPTERS.
    recipes_negligible_names: list[str] = ["salt", "pepper", "water"]

    household_timezone: str = "America/Los_Angeles"
    # The order the household's tills print dates in, for a receipt date the model
    # returns as printed rather than as ISO (#58). One order per deployment: a
    # date like 07/04/26 is never guessed receipt by receipt.
    receipt_date_order: Literal["MDY", "DMY", "YMD"] = "MDY"
    currency: str = "USD"
    # Unit prices are shown per lb, oz or fl oz ("us") or per kg or L ("metric");
    # they are stored and compared per g and ml either way (issue 245).
    unit_display: Literal["us", "metric"] = "us"
    ingest_lock_timeout_seconds: int = 600
    # After this long with receipts waiting and no stage finished, Home says reading
    # has stalled rather than implying progress: a stopped worker must not look
    # like a busy one (D21), nor a busy one like a stopped one.
    ingest_stall_minutes: int = 10

    # Resolution ladder.
    price_outlier_factor: Decimal = Decimal("2")  # flag when implied unit price is off by this
    alias_fuzzy_threshold: Decimal = Decimal("0.35")  # trigram similarity for fuzzy alias hints
    llm_shortlist_size: int = 10
    llm_ranker_enabled: bool = True  # ask the model to rank shortlists during resolution
    price_plausibility_factor: Decimal = Decimal("5")  # shortlist narrowing where history exists

    # A price older than this many days is marked stale (shown, never expired).
    # How fast a food spoils says nothing about how fast its price moves.
    stale_after_days: int = 90

    # Nightly backups (the 2026-12 review's Part 1). Off by default: a deployment
    # with no backup drive mounted must come up regardless, so the loop idles and
    # says so once rather than failing. BACKUP_AT is HH:MM in HOUSEHOLD_TIMEZONE,
    # BACKUP_KEEP the number of good slot directories kept, DISK_WARN_GB the free
    # space on the receipts disk under which the `disk` check turns amber. The
    # backup target itself is a bind mount, not a setting: the container sees only
    # /backups, so the host's drive name never reaches the application.
    backup_enabled: bool = False
    backup_at: str = "03:30"
    backup_keep: int = 7
    # The newest good backup of each of this many past months is kept as well; 0 is off.
    backup_keep_monthly: int = 3
    disk_warn_gb: int = 5
    # The throwaway server `kerp backup-drill` restores into, as an owner-role URL
    # on its maintenance database. Compose sets it for the `backup` service and
    # points it at the `drill-db` container, whose data directory sits on the
    # backup drive rather than on Docker's VM disk: a restored copy of the whole
    # database must not be able to fill the disk the live one is on. Empty means
    # no drill server is configured and `kerp backup-drill` says so.
    drill_database_url: str = ""

    # Drive times (17, 4B). ROUTING_URL is an OSRM table service, reached only
    # when set: empty means every leg is an estimate, marked so, and the planner
    # plans regardless (P2, P3). ROUTING_BBOX is host-only (`make routing-prepare`)
    # and deliberately not a setting here.
    routing_url: str = ""
    routing_timeout_s: float = 5.0
    # An estimate is haversine × the road factor at the speed of the distance's
    # band; the tables are parsed by app.services.travel_tables and validated below.
    plan_estimate_road_factor: Decimal = Decimal("1.3")
    plan_estimate_speed_bands: str = "3:30,15:40,:60"
    # Free-flow understates the household's traffic: hour bands in
    # household_timezone and the factor applied inside each, 1.0 outside.
    plan_traffic_multipliers: str = "weekday=06-10:1.35,10-15:1.15,15-20:1.45;weekend=09-19:1.15"
    # The household's value of an hour, which the planner trades against money
    # (P4); a plan may override it.
    plan_value_of_time_per_hour: Decimal = Decimal("20.00")
    # Candidates for a trip: active vendor locations within this straight-line
    # radius of the kitchen, at most this many nearest (17, 4B).
    plan_candidate_radius_km: Decimal = Decimal("25")
    plan_max_candidates: int = 15

    @field_validator(
        "plan_estimate_road_factor", "plan_value_of_time_per_hour", "plan_candidate_radius_km"
    )
    @classmethod
    def _positive(cls, value: Decimal, info: ValidationInfo) -> Decimal:
        if not value.is_finite() or value <= 0:
            raise ValueError(f"{info.field_name} must be a positive number")
        return value

    @field_validator("cpi_area")
    @classmethod
    def _cpi_area(cls, value: str) -> str:
        return cpi_areas.check(value)  # raises ValueError naming the valid codes

    @field_validator("plan_estimate_speed_bands")
    @classmethod
    def _speed_bands(cls, value: str) -> str:
        travel_tables.speed_bands(value)  # raises ValueError with the reason
        return value

    @field_validator("plan_traffic_multipliers")
    @classmethod
    def _multipliers(cls, value: str) -> str:
        travel_tables.multipliers(value)
        return value

    @field_validator("plan_max_candidates")
    @classmethod
    def _max_candidates(cls, value: int) -> int:
        if not 1 <= value <= 15:
            raise ValueError("plan_max_candidates must be between 1 and 15 (the enumeration bound)")
        return value

    @field_validator("routing_timeout_s")
    @classmethod
    def _timeout(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("routing_timeout_s must be positive")
        return value

    session_ttl_days: int = 30
    idempotency_ttl_hours: int = 24
    cookie_name: str = "kerp_session"
    cookie_secure: bool = False
    model_server_timeout_seconds: float = 2.0

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
