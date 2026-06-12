from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from crypto_scout.config import Settings
from crypto_scout.scanner import StrengthScanner


ROOT_DIR = Path(__file__).resolve().parent


def configure_logging() -> None:
    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    root.addHandler(console)


def print_summary(report: dict) -> None:
    print("\n=== 本輪前三觀察名單 ===")
    for rank, signal in enumerate(report["signals"], start=1):
        print(
            f"#{rank} {signal['symbol']:<14} 分數 {signal['score']:>5.1f} | "
            f"1h {signal['ret_1h']:+.2%} | 4h {signal['ret_4h']:+.2%} | "
            f"量能 {signal['volume_ratio_1h']:.2f}x | OI 4h {signal['oi_change_4h']:+.2%}"
        )
    print(f"完整 JSON：{ROOT_DIR / 'latest_report.json'}\n")


def run_once(scanner: StrengthScanner, dry_run: bool) -> bool:
    try:
        signals, scanned_count = scanner.scan()
        if not signals:
            raise RuntimeError("本輪沒有足夠資料產生候選")
        report = scanner.publish(signals, scanned_count, dry_run=dry_run)
        print_summary(report)
        return True
    except Exception:
        logging.exception("掃描失敗")
        return False


def seconds_until_next_hour(delay_minutes: int) -> float:
    now = datetime.now().astimezone()
    next_run = (now + timedelta(hours=1)).replace(minute=delay_minutes, second=0, microsecond=0)
    if now.minute < delay_minutes:
        next_run = now.replace(minute=delay_minutes, second=0, microsecond=0)
    return max(1.0, (next_run - now).total_seconds())


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path not in {"/", "/health"}:
            self.send_error(404)
            return
        body = b'{"status":"ok","service":"crypto-strength-scout"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def start_health_server(port: int) -> None:
    server = ThreadingHTTPServer(("0.0.0.0", port), HealthHandler)
    Thread(target=server.serve_forever, daemon=True).start()
    logging.info("健康檢查服務已啟動：http://0.0.0.0:%s/health", port)


def main() -> int:
    parser = argparse.ArgumentParser(description="每小時高波動強勢加密幣掃描器")
    parser.add_argument("--daemon", action="store_true", help="常駐執行，每個整點後 3 分鐘掃描")
    parser.add_argument("--dry-run", action="store_true", help="取得真實資料但不發 Discord")
    parser.add_argument("--wait-first", action="store_true", help="daemon 啟動後先等待下一個排程")
    args = parser.parse_args()

    configure_logging()
    settings = Settings.load(ROOT_DIR)
    scanner = StrengthScanner(settings)

    if not args.daemon:
        return 0 if run_once(scanner, args.dry_run) else 1

    if not args.dry_run and not settings.discord_webhook_url:
        logging.critical("缺少必要環境變數 DISCORD_WEBHOOK_URL，服務停止")
        return 2

    start_health_server(settings.port)
    if not args.wait_first:
        run_once(scanner, args.dry_run)
    while True:
        wait_seconds = seconds_until_next_hour(settings.schedule_minute)
        logging.info("下次掃描於約 %.1f 分鐘後", wait_seconds / 60)
        time.sleep(wait_seconds)
        run_once(scanner, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
