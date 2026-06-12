# 高波動強勢幣掃描器

可直接從 GitHub 部署至 Zeabur。容器啟動後立即掃描一次，之後每個整點後 3 分鐘掃描 Binance USDⓈ-M Futures，將前三個異常強勢且未明顯過熱的候選送至 Discord。

## Zeabur 部署

1. 將此資料夾上傳到 GitHub repository。
2. Zeabur 建立 Project，選擇 `Add Service -> Git` 並連接該 repository。
3. 在服務的 `Variables -> Edit as Raw` 貼入：

```env
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/你的Webhook
TZ=Asia/Taipei
```

Zeabur 會自動使用根目錄 `Dockerfile` 建置並啟動，不需設定啟動指令或網域。

## 可選環境變數

```env
MIN_QUOTE_VOLUME_USDT=15000000
MIN_TRADE_COUNT_24H=5000
PRESELECT_LIMIT=36
TOP_N=3
MAX_WORKERS=8
REQUEST_TIMEOUT_SECONDS=15
SCHEDULE_MINUTE=3
EXCLUDED_BASES=BTC,ETH,BNB,SOL,XRP,USDC,USDT,FDUSD,TUSD,USDP,DAI
```

程式只使用 Binance 公開市場 API，不需要 Binance API Key。這是觀察名單工具，不是獲利保證；高波動幣可能被操縱或瞬間反轉。
