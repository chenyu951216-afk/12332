from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


DEFAULT_EXCLUDED_BASES = {
    "BTC",
    "ETH",
    "BNB",
    "SOL",
    "XRP",
    "USDC",
    "USDT",
    "FDUSD",
    "TUSD",
    "USDP",
    "DAI",
}


def env_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)).strip())


def env_float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)).strip())


@dataclass(slots=True)
class Settings:
    base_url: str = "https://fapi.binance.com"
    discord_webhook_url: str = ""
    min_quote_volume_usdt: float = 15_000_000
    min_trade_count_24h: int = 5_000
    preselect_limit: int = 36
    top_n: int = 3
    max_workers: int = 8
    request_timeout_seconds: int = 15
    schedule_minute: int = 3
    port: int = 8080
    excluded_bases: set[str] = field(default_factory=lambda: set(DEFAULT_EXCLUDED_BASES))
    root_dir: Path = field(default_factory=lambda: Path.cwd())

    @property
    def state_path(self) -> Path:
        return self.root_dir / "state.json"

    @property
    def report_path(self) -> Path:
        return self.root_dir / "latest_report.json"

    @classmethod
    def load(cls, root_dir: Path) -> "Settings":
        excluded = os.getenv("EXCLUDED_BASES", ",".join(sorted(DEFAULT_EXCLUDED_BASES)))
        top_n = max(1, min(10, env_int("TOP_N", 3)))
        return cls(
            base_url=os.getenv("BINANCE_BASE_URL", "https://fapi.binance.com").strip(),
            discord_webhook_url=os.getenv("DISCORD_WEBHOOK_URL", "").strip(),
            min_quote_volume_usdt=env_float("MIN_QUOTE_VOLUME_USDT", 15_000_000),
            min_trade_count_24h=env_int("MIN_TRADE_COUNT_24H", 5_000),
            preselect_limit=max(top_n, env_int("PRESELECT_LIMIT", 36)),
            top_n=top_n,
            max_workers=max(1, min(16, env_int("MAX_WORKERS", 8))),
            request_timeout_seconds=max(5, env_int("REQUEST_TIMEOUT_SECONDS", 15)),
            schedule_minute=max(0, min(59, env_int("SCHEDULE_MINUTE", 3))),
            port=env_int("PORT", 8080),
            excluded_bases={item.strip().upper() for item in excluded.split(",") if item.strip()},
            root_dir=root_dir,
        )
