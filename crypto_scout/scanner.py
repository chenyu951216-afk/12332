from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

from .api import BinanceFuturesClient
from .config import Settings
from .discord import build_payload, send_webhook
from .scoring import Signal, build_signal, preselect_candidates, score_signals


LOGGER = logging.getLogger(__name__)


class StrengthScanner:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = BinanceFuturesClient(
            settings.base_url,
            timeout=settings.request_timeout_seconds,
        )

    def scan(self) -> tuple[list[Signal], int]:
        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=3) as executor:
            exchange_future = executor.submit(self.client.exchange_info)
            tickers_future = executor.submit(self.client.tickers_24h)
            premium_future = executor.submit(self.client.premium_index)
            exchange_info = exchange_future.result()
            tickers = tickers_future.result()
            premiums = premium_future.result()

        candidates = preselect_candidates(
            exchange_info.get("symbols", []),
            tickers,
            self.settings.excluded_bases,
            self.settings.min_quote_volume_usdt,
            self.settings.min_trade_count_24h,
            self.settings.preselect_limit,
        )
        premium_map = {item.get("symbol"): item for item in premiums}
        LOGGER.info("初篩得到 %s 個候選，開始完整分析", len(candidates))

        signals: list[Signal] = []
        with ThreadPoolExecutor(max_workers=self.settings.max_workers) as executor:
            futures = {
                executor.submit(
                    self._analyze_symbol,
                    metadata,
                    ticker,
                    premium_map.get(metadata["symbol"], {}),
                ): metadata["symbol"]
                for metadata, ticker in candidates
            }
            for future in as_completed(futures):
                symbol = futures[future]
                try:
                    signals.append(future.result())
                except Exception as exc:
                    LOGGER.warning("略過 %s：%s", symbol, exc)

        ranked = score_signals(signals)
        self._attach_previous_ranks(ranked)
        elapsed = time.monotonic() - started
        LOGGER.info("完成 %s 個候選分析，耗時 %.1f 秒", len(ranked), elapsed)
        return ranked[: self.settings.top_n], len(ranked)

    def _analyze_symbol(
        self,
        metadata: dict[str, Any],
        ticker: dict[str, Any],
        premium: dict[str, Any],
    ) -> Signal:
        symbol = metadata["symbol"]
        with ThreadPoolExecutor(max_workers=3) as executor:
            klines_future = executor.submit(self.client.klines, symbol)
            oi_future = executor.submit(self.client.open_interest_history, symbol)
            taker_future = executor.submit(self.client.taker_buy_sell, symbol)
            return build_signal(
                metadata,
                ticker,
                premium,
                klines_future.result(),
                oi_future.result(),
                taker_future.result(),
            )

    def publish(self, signals: list[Signal], scanned_count: int, dry_run: bool = False) -> dict[str, Any]:
        generated_at = datetime.now().astimezone()
        payload = build_payload(signals, scanned_count, generated_at)
        report = {
            "generated_at": generated_at.isoformat(),
            "scanned_count": scanned_count,
            "signals": [signal.to_dict() for signal in signals],
            "discord_payload": payload,
        }
        self.settings.report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self._save_state(signals, generated_at.isoformat())

        if dry_run:
            LOGGER.info("dry-run：未發送 Discord，報告已寫入 %s", self.settings.report_path)
        else:
            if not self.settings.discord_webhook_url:
                raise RuntimeError("缺少 DISCORD_WEBHOOK_URL；請建立 .env，或先使用 --dry-run")
            send_webhook(
                self.settings.discord_webhook_url,
                payload,
                timeout=self.settings.request_timeout_seconds,
            )
            LOGGER.info("已發送 Discord Webhook")
        return report

    def _attach_previous_ranks(self, ranked: list[Signal]) -> None:
        state = _read_json(self.settings.state_path)
        old_ranks = state.get("ranks", {}) if isinstance(state, dict) else {}
        for signal in ranked:
            old_rank = old_ranks.get(signal.symbol)
            signal.previous_rank = int(old_rank) if old_rank is not None else None

    def _save_state(self, signals: list[Signal], generated_at: str) -> None:
        state = {
            "generated_at": generated_at,
            "ranks": {signal.symbol: rank for rank, signal in enumerate(signals, start=1)},
        }
        self.settings.state_path.write_text(
            json.dumps(state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}

