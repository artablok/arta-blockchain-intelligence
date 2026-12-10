"""Runtime configuration, read from environment variables (and an optional .env file).

Nothing secret is ever written to disk by this module. The API key is read from
``CMC_API_KEY`` (or ``CMC_PRO_API_KEY``) and only ever sent as the
``X-CMC_PRO_API_KEY`` header to pro-api.coinmarketcap.com.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # optional dependency
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover
    pass

ROOT = Path(__file__).resolve().parent.parent

MODES = ("auto", "live", "keyless", "replay")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    api_key: str | None = field(
        default_factory=lambda: os.environ.get("CMC_API_KEY") or os.environ.get("CMC_PRO_API_KEY") or None
    )
    # auto    -> keyed live calls if a key is present, otherwise keyless public API, replay snapshots on failure
    # live    -> keyed live calls only
    # keyless -> keyless public API only
    # replay  -> offline: answer every request from recorded snapshots (demo / tests / CI)
    mode: str = field(default_factory=lambda: os.environ.get("ARTA_MODE", "auto").lower())
    base_url: str = "https://pro-api.coinmarketcap.com"
    keyless_prefix: str = "/public-api"
    cache_dir: Path = field(default_factory=lambda: Path(os.environ.get("ARTA_CACHE_DIR", ROOT / ".cache")))
    snapshot_dir: Path = field(default_factory=lambda: Path(os.environ.get("ARTA_SNAPSHOT_DIR", ROOT / "demo" / "snapshots")))
    record_snapshots: bool = field(default_factory=lambda: os.environ.get("ARTA_RECORD", "0") == "1")
    cache_ttl: int = field(default_factory=lambda: _int("ARTA_CACHE_TTL", 120))
    # Requests per minute we allow ourselves (sliding window). Keep below the plan limit shown by `arta check`.
    rate_per_min: int = field(default_factory=lambda: _int("ARTA_RATE_PER_MIN", 40))
    # Web API guardrails. These are per-process limits; use a shared gateway/Redis limiter for multi-worker deployments.
    api_client_requests_per_min: int = field(default_factory=lambda: _int("ARTA_API_CLIENT_REQUESTS_PER_MIN", 30))
    api_client_work_units_per_min: int = field(default_factory=lambda: _int("ARTA_API_CLIENT_WORK_UNITS_PER_MIN", 20))
    api_global_work_units_per_min: int = field(default_factory=lambda: _int("ARTA_API_GLOBAL_WORK_UNITS_PER_MIN", 120))
    api_admin_key: str | None = field(default_factory=lambda: os.environ.get("ARTA_API_ADMIN_KEY") or None)
    max_market_scan_limit: int = field(default_factory=lambda: _int("ARTA_MAX_MARKET_SCAN_LIMIT", 500))
    timeout: float = 20.0
    threat_feed_url: str = field(
        default_factory=lambda: os.environ.get(
            "ARTA_THREAT_FEED_URL",
            "https://raw.githubusercontent.com/artablok/crypto-security-research/main/database/scam_tokens.json",
        )
    )

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise ValueError(f"ARTA_MODE must be one of {MODES}, got {self.mode!r}")

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)

    def public_view(self) -> dict:
        """Settings safe to show in the UI (never includes the key)."""
        return {
            "mode": self.mode,
            "api_key_configured": self.has_key,
            "effective_source": self.effective_source(),
            "cache_ttl_s": self.cache_ttl,
            "rate_per_min": self.rate_per_min,
        }

    def effective_source(self) -> str:
        if self.mode == "replay":
            return "replay"
        if self.mode == "live" or (self.mode == "auto" and self.has_key):
            return "live"
        return "keyless"
