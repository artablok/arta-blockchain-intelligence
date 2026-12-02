"""Optional threat-intelligence enrichment from Arta Blockchain's public scam-token database (Arta Security Lab)
(github.com/artablok/crypto-security-research). Disabled with ``ARTA_THREAT_FEED_URL=off``.

Two published formats are accepted:
  {"tokens": [{"network", "address", "symbol", "risk"}]}
  [{"network": "Solana", "scam_tokens": [{"address", "symbol", "type", ...}]}]
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import httpx

from .config import Settings


def parse_feed(doc) -> dict[str, dict]:
    index: dict[str, dict] = {}
    if isinstance(doc, dict) and isinstance(doc.get("tokens"), list):
        for t in doc["tokens"]:
            a = (t.get("address") or "").strip()
            if a:
                index[a.lower()] = {"network": t.get("network"), "symbol": t.get("symbol"), "risk": t.get("risk", "high"), "source": doc.get("source")}
    elif isinstance(doc, list):
        for group in doc:
            for t in group.get("scam_tokens") or []:
                a = (t.get("address") or "").strip()
                if a:
                    index[a.lower()] = {"network": group.get("network"), "symbol": t.get("symbol"), "risk": "high", "type": t.get("type"),
                                        "source": t.get("reported_by")}
    return index


class ThreatFeed:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._index: dict[str, dict] | None = None
        self._loaded_at = 0.0
        self._lock = threading.Lock()
        self.cache_file: Path = settings.cache_dir / "threatfeed.json"

    def index(self) -> dict[str, dict]:
        with self._lock:
            if self._index is not None and time.time() - self._loaded_at < 6 * 3600:
                return self._index
            self._index = self._load()
            self._loaded_at = time.time()
            return self._index

    def lookup(self, address: str | None) -> dict | None:
        if not address:
            return None
        return self.index().get(address.lower())

    def _load(self) -> dict[str, dict]:
        urls = [u.strip() for u in (self.settings.threat_feed_url or "").split(",") if u.strip()]
        if not urls or urls == ["off"]:
            return {}
        merged: dict[str, dict] = {}
        offline = self.settings.mode == "replay"
        for u in urls:
            try:
                if offline:
                    raise OSError("replay mode")
                r = httpx.get(u, timeout=8)
                r.raise_for_status()
                merged.update(parse_feed(r.json()))
            except Exception:
                continue
        if merged:
            try:
                self.cache_file.write_text(json.dumps(merged), encoding="utf-8")
            except OSError:
                pass
            return merged
        if self.cache_file.exists():
            try:
                return json.loads(self.cache_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        return {}
