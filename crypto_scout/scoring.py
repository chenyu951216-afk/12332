from __future__ import annotations

import math
import statistics
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
        return number if math.isfinite(number) else default
    except (TypeError, ValueError):
        return default


def percent_change(current: float, previous: float) -> float:
    if previous <= 0:
        return 0.0
    return current / previous - 1.0


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def percentile_ranks(values: list[float]) -> list[float]:
    if len(values) <= 1:
        return [0.5] * len(values)
    ordered = sorted(values)
    ranks: list[float] = []
    for value in values:
        first = ordered.index(value)
        last = len(ordered) - 1 - ordered[::-1].index(value)
        ranks.append(((first + last) / 2) / (len(ordered) - 1))
    return ranks


@dataclass(slots=True)
class Signal:
    symbol: str
    base_asset: str
    price: float
    quote_volume_24h: float
    trade_count_24h: int
    onboard_days: float
    funding_rate: float
    ret_1h: float
    ret_4h: float
    ret_12h: float
    ret_24h: float
    ret_72h: float
    volume_ratio_1h: float
    volume_ratio_4h: float
    oi_change_4h: float
    oi_change_24h: float
    oi_value: float
    taker_buy_sell_ratio: float
    distance_to_24h_high: float
    range_position_72h: float
    score: float = 0.0
    confidence: str = ""
    reasons: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    previous_rank: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _closed_bars(klines: list[list[Any]], now_ms: int) -> list[list[Any]]:
    bars = [bar for bar in klines if len(bar) > 7 and int(bar[6]) < now_ms]
    if len(bars) < 74:
        raise ValueError(f"已收盤 1h K 線不足：{len(bars)}")
    return bars[-80:]


def build_signal(
    metadata: dict[str, Any],
    ticker: dict[str, Any],
    premium: dict[str, Any],
    klines: list[list[Any]],
    oi_history: list[dict[str, Any]],
    taker_history: list[dict[str, Any]],
    now_ms: int | None = None,
) -> Signal:
    now_ms = now_ms or int(time.time() * 1000)
    bars = _closed_bars(klines, now_ms)
    closes = [safe_float(bar[4]) for bar in bars]
    highs = [safe_float(bar[2]) for bar in bars]
    lows = [safe_float(bar[3]) for bar in bars]
    quote_volumes = [safe_float(bar[7]) for bar in bars]

    latest = closes[-1]
    prior_24_volumes = quote_volumes[-25:-1]
    median_24_volume = statistics.median(prior_24_volumes) or 1.0
    mean_prior_volume = statistics.fmean(prior_24_volumes) or 1.0

    oi_values = [safe_float(item.get("sumOpenInterest")) for item in oi_history]
    oi_usd_values = [safe_float(item.get("sumOpenInterestValue")) for item in oi_history]
    if len(oi_values) < 25:
        raise ValueError(f"OI 歷史不足：{len(oi_values)}")

    recent_taker = taker_history[-4:]
    buy_volume = sum(safe_float(item.get("buyVol")) for item in recent_taker)
    sell_volume = sum(safe_float(item.get("sellVol")) for item in recent_taker)
    taker_ratio = buy_volume / sell_volume if sell_volume > 0 else 1.0

    high_24 = max(highs[-25:-1])
    high_72 = max(highs[-73:-1])
    low_72 = min(lows[-73:-1])
    range_width = high_72 - low_72

    onboard_ms = int(metadata.get("onboardDate") or now_ms)
    onboard_days = max(0.0, (now_ms - onboard_ms) / 86_400_000)

    return Signal(
        symbol=metadata["symbol"],
        base_asset=metadata["baseAsset"],
        price=latest,
        quote_volume_24h=safe_float(ticker.get("quoteVolume")),
        trade_count_24h=int(ticker.get("count") or 0),
        onboard_days=onboard_days,
        funding_rate=safe_float(premium.get("lastFundingRate")),
        ret_1h=percent_change(latest, closes[-2]),
        ret_4h=percent_change(latest, closes[-5]),
        ret_12h=percent_change(latest, closes[-13]),
        ret_24h=percent_change(latest, closes[-25]),
        ret_72h=percent_change(latest, closes[-73]),
        volume_ratio_1h=quote_volumes[-1] / median_24_volume,
        volume_ratio_4h=statistics.fmean(quote_volumes[-4:]) / mean_prior_volume,
        oi_change_4h=percent_change(oi_values[-1], oi_values[-5]),
        oi_change_24h=percent_change(oi_values[-1], oi_values[-25]),
        oi_value=oi_usd_values[-1] if oi_usd_values else 0.0,
        taker_buy_sell_ratio=taker_ratio,
        distance_to_24h_high=percent_change(latest, high_24),
        range_position_72h=(latest - low_72) / range_width if range_width > 0 else 0.5,
    )


def _novelty_score(days: float) -> float:
    if days < 7:
        return 0.0
    if days <= 120:
        return 1.0
    if days <= 365:
        return 0.7
    return 0.3


def _breakout_score(signal: Signal) -> float:
    distance_score = 1.0 - clamp(abs(signal.distance_to_24h_high) / 0.06, 0.0, 1.0)
    range_score = 1.0 - clamp(abs(signal.range_position_72h - 0.78) / 0.45, 0.0, 1.0)
    return 0.65 * distance_score + 0.35 * range_score


def score_signals(signals: list[Signal]) -> list[Signal]:
    if not signals:
        return []

    metrics: dict[str, list[float]] = {
        "momentum": [s.ret_4h + 0.35 * s.ret_12h for s in signals],
        "volume": [math.log1p(max(0.0, s.volume_ratio_1h + s.volume_ratio_4h)) for s in signals],
        "oi": [s.oi_change_4h + 0.35 * s.oi_change_24h for s in signals],
        "taker": [s.taker_buy_sell_ratio for s in signals],
        "liquidity": [math.log1p(s.quote_volume_24h) for s in signals],
    }
    ranks = {name: percentile_ranks(values) for name, values in metrics.items()}

    for index, signal in enumerate(signals):
        base_score = (
            23 * ranks["volume"][index]
            + 19 * ranks["oi"][index]
            + 16 * ranks["momentum"][index]
            + 13 * ranks["taker"][index]
            + 12 * _breakout_score(signal)
            + 9 * ranks["liquidity"][index]
            + 8 * _novelty_score(signal.onboard_days)
        )

        penalty = 0.0
        penalty += clamp((signal.ret_1h - 0.05) / 0.08, 0.0, 1.0) * 14
        penalty += clamp((signal.ret_4h - 0.08) / 0.14, 0.0, 1.0) * 18
        penalty += clamp((signal.ret_24h - 0.15) / 0.30, 0.0, 1.0) * 20
        penalty += clamp((signal.ret_72h - 0.30) / 0.55, 0.0, 1.0) * 12
        penalty += clamp((signal.funding_rate - 0.0010) / 0.004, 0.0, 1.0) * 10
        penalty += clamp((-signal.funding_rate - 0.0030) / 0.007, 0.0, 1.0) * 5
        penalty += clamp((signal.oi_change_4h - 0.25) / 0.50, 0.0, 1.0) * 8
        penalty += 8 if signal.ret_4h < 0 else 0
        penalty += 6 if signal.volume_ratio_1h < 0.8 else 0
        penalty += 5 if signal.oi_change_4h < -0.02 else 0
        penalty += 8 if signal.onboard_days < 7 else 0
        penalty += 30 if signal.ret_4h > 0.10 and signal.ret_24h > 0.20 else 0
        penalty += 15 if signal.ret_24h > 0.35 else 0
        signal.score = round(clamp(base_score - penalty, 0.0, 100.0), 1)
        signal.confidence = "高" if signal.score >= 72 else "中" if signal.score >= 55 else "低"
        signal.reasons = _reasons(signal)
        signal.risks = _risks(signal)

    return sorted(signals, key=lambda item: item.score, reverse=True)


def _reasons(signal: Signal) -> list[str]:
    items: list[tuple[float, str]] = [
        (signal.volume_ratio_1h, f"1h 成交量為近 24h 中位數 {signal.volume_ratio_1h:.1f} 倍"),
        (signal.oi_change_4h * 30, f"4h OI 增加 {signal.oi_change_4h:+.1%}"),
        ((signal.taker_buy_sell_ratio - 1) * 2, f"近 4h 主動買/賣比 {signal.taker_buy_sell_ratio:.2f}"),
        (signal.ret_4h * 15, f"4h 價格動能 {signal.ret_4h:+.1%}"),
        ((0.05 - abs(signal.distance_to_24h_high)) * 8, f"距 24h 高點 {signal.distance_to_24h_high:+.1%}"),
    ]
    return [text for value, text in sorted(items, reverse=True)[:3] if value > 0]


def _risks(signal: Signal) -> list[str]:
    risks: list[str] = []
    if signal.ret_1h > 0.06:
        risks.append(f"1h 已急漲 {signal.ret_1h:+.1%}，避免追價")
    if signal.ret_4h > 0.10:
        risks.append(f"4h 已急漲 {signal.ret_4h:+.1%}，等待回踩確認")
    if signal.ret_24h > 0.18:
        risks.append(f"24h 已上漲 {signal.ret_24h:+.1%}，可能過熱")
    if signal.funding_rate > 0.001:
        risks.append(f"正資金費率 {signal.funding_rate:+.3%}，多方槓桿擁擠")
    if signal.funding_rate < -0.001:
        risks.append(f"負資金費率 {signal.funding_rate:+.3%}，軋空與反轉波動高")
    if signal.oi_change_4h > 0.25:
        risks.append(f"4h OI 暴增 {signal.oi_change_4h:+.1%}，清算風險升高")
    if signal.oi_change_4h < 0:
        risks.append("價格動能未獲 OI 增長確認")
    if signal.volume_ratio_1h < 1:
        risks.append("最新成交量未高於基準")
    if signal.onboard_days < 30:
        risks.append(f"上市僅約 {signal.onboard_days:.0f} 天，波動與插針風險高")
    if not risks:
        risks.append("跌破近 4h 結構或量能快速萎縮時，訊號失效")
    return risks[:3]


def preselect_candidates(
    symbols: Iterable[dict[str, Any]],
    tickers: list[dict[str, Any]],
    excluded_bases: set[str],
    min_quote_volume: float,
    min_trade_count: int,
    limit: int,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    ticker_map = {item.get("symbol"): item for item in tickers}
    candidates: list[tuple[float, dict[str, Any], dict[str, Any]]] = []

    for metadata in symbols:
        symbol = metadata.get("symbol", "")
        base = metadata.get("baseAsset", "")
        ticker = ticker_map.get(symbol)
        if (
            not ticker
            or metadata.get("status") != "TRADING"
            or metadata.get("contractType") != "PERPETUAL"
            or metadata.get("quoteAsset") != "USDT"
            or base in excluded_bases
            or any(token in base for token in ("UP", "DOWN", "BULL", "BEAR"))
        ):
            continue

        quote_volume = safe_float(ticker.get("quoteVolume"))
        trades = int(ticker.get("count") or 0)
        change = safe_float(ticker.get("priceChangePercent")) / 100
        high = safe_float(ticker.get("highPrice"))
        low = safe_float(ticker.get("lowPrice"))
        last = safe_float(ticker.get("lastPrice"))
        volatility = (high - low) / last if last > 0 else 0

        if quote_volume < min_quote_volume or trades < min_trade_count:
            continue
        if change < -0.08 or change > 0.45:
            continue

        positive_momentum = clamp((change + 0.02) / 0.20, 0.0, 1.0)
        healthy_volatility = 1.0 - clamp(abs(volatility - 0.12) / 0.25, 0.0, 1.0)
        liquidity = clamp(math.log10(max(quote_volume, 1)) / 10, 0.0, 1.0)
        pre_score = 0.45 * positive_momentum + 0.35 * healthy_volatility + 0.20 * liquidity
        candidates.append((pre_score, metadata, ticker))

    candidates.sort(key=lambda item: item[0], reverse=True)
    return [(metadata, ticker) for _, metadata, ticker in candidates[:limit]]
