from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .scoring import Signal


def _pct(value: float) -> str:
    return f"{value:+.2%}"


def _money(value: float) -> str:
    if value >= 1_000_000_000:
        return f"${value / 1_000_000_000:.2f}B"
    if value >= 1_000_000:
        return f"${value / 1_000_000:.1f}M"
    return f"${value:,.0f}"


def _rank_change(signal: Signal, rank: int) -> str:
    if signal.previous_rank is None:
        return "NEW"
    delta = signal.previous_rank - rank
    return f"↑{delta}" if delta > 0 else f"↓{abs(delta)}" if delta < 0 else "持平"


def build_payload(signals: list[Signal], scanned_count: int, generated_at: datetime) -> dict[str, Any]:
    embeds: list[dict[str, Any]] = []
    colors = [0xF1C40F, 0xBDC3C7, 0xCD7F32]

    for rank, signal in enumerate(signals, start=1):
        reasons = "\n".join(f"• {item}" for item in signal.reasons) or "• 無明顯單一驅動，屬綜合排名"
        risks = "\n".join(f"• {item}" for item in signal.risks)
        embeds.append(
            {
                "title": f"#{rank} {signal.symbol}｜異常強勢分 {signal.score:.1f}（{signal.confidence}）",
                "url": f"https://www.binance.com/en/futures/{signal.symbol}",
                "color": colors[min(rank - 1, len(colors) - 1)],
                "description": f"名次變化：{_rank_change(signal, rank)}｜僅列入觀察，不是進場訊號",
                "fields": [
                    {
                        "name": "價格動能",
                        "value": (
                            f"價格 `{signal.price:g}`\n"
                            f"1h `{_pct(signal.ret_1h)}`｜4h `{_pct(signal.ret_4h)}`\n"
                            f"24h `{_pct(signal.ret_24h)}`｜72h `{_pct(signal.ret_72h)}`"
                        ),
                        "inline": True,
                    },
                    {
                        "name": "前兆數據",
                        "value": (
                            f"量能 `{signal.volume_ratio_1h:.2f}x`\n"
                            f"OI 4h `{_pct(signal.oi_change_4h)}`\n"
                            f"主動買賣比 `{signal.taker_buy_sell_ratio:.2f}`"
                        ),
                        "inline": True,
                    },
                    {
                        "name": "市場狀態",
                        "value": (
                            f"24h 成交額 `{_money(signal.quote_volume_24h)}`\n"
                            f"OI 名目值 `{_money(signal.oi_value)}`\n"
                            f"資金費率 `{_pct(signal.funding_rate)}`"
                        ),
                        "inline": True,
                    },
                    {"name": "入選原因", "value": reasons, "inline": False},
                    {"name": "風險 / 失效觀察", "value": risks, "inline": False},
                ],
                "footer": {"text": "高波動幣掃描器｜請自行風控，勿因排名追價"},
            }
        )

    return {
        "content": (
            f"**每小時高波動強勢幣觀察｜{generated_at:%Y-%m-%d %H:%M}**\n"
            f"本輪完整分析 {scanned_count} 個候選，列出綜合排名前三。"
        ),
        "embeds": embeds,
        "allowed_mentions": {"parse": []},
    }


def send_webhook(webhook_url: str, payload: dict[str, Any], timeout: int = 15) -> None:
    request = Request(
        webhook_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "crypto-strength-scout/1.0"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            if response.status not in {200, 204}:
                raise RuntimeError(f"Discord 回傳 HTTP {response.status}")
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"Discord Webhook 發送失敗：{exc}") from exc

