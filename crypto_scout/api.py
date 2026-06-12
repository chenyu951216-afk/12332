from __future__ import annotations

import json
import logging
import random
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


LOGGER = logging.getLogger(__name__)


class ApiError(RuntimeError):
    pass


class BinanceFuturesClient:
    def __init__(self, base_url: str, timeout: int = 15) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        query = f"?{urlencode(params)}" if params else ""
        url = f"{self.base_url}{path}{query}"
        last_error: Exception | None = None

        for attempt in range(4):
            request = Request(
                url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "crypto-strength-scout/1.0",
                },
            )
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except HTTPError as exc:
                last_error = exc
                if exc.code not in {418, 429, 500, 502, 503, 504}:
                    break
                retry_after = float(exc.headers.get("Retry-After", "0") or 0)
                delay = max(retry_after, 1.5 * (2**attempt)) + random.random()
                LOGGER.warning("API HTTP %s，%.1f 秒後重試：%s", exc.code, delay, path)
                time.sleep(delay)
            except (URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
                delay = 1.0 * (2**attempt) + random.random()
                LOGGER.warning("API 連線失敗，%.1f 秒後重試：%s", delay, path)
                time.sleep(delay)

        raise ApiError(f"無法取得 Binance API {path}: {last_error}")

    def exchange_info(self) -> dict[str, Any]:
        return self.get("/fapi/v1/exchangeInfo")

    def tickers_24h(self) -> list[dict[str, Any]]:
        return self.get("/fapi/v1/ticker/24hr")

    def premium_index(self) -> list[dict[str, Any]]:
        return self.get("/fapi/v1/premiumIndex")

    def klines(self, symbol: str, limit: int = 90) -> list[list[Any]]:
        return self.get(
            "/fapi/v1/klines",
            {"symbol": symbol, "interval": "1h", "limit": limit},
        )

    def open_interest_history(self, symbol: str, limit: int = 30) -> list[dict[str, Any]]:
        return self.get(
            "/futures/data/openInterestHist",
            {"symbol": symbol, "period": "1h", "limit": limit},
        )

    def taker_buy_sell(self, symbol: str, limit: int = 12) -> list[dict[str, Any]]:
        return self.get(
            "/futures/data/takerlongshortRatio",
            {"symbol": symbol, "period": "1h", "limit": limit},
        )

