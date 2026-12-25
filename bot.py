"""Gold signal bot: sends Telegram messages only, never places trades."""
import csv, json, os, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

FAST, SLOW, PERIOD = 9, 21, 14
SL_ATR, TP_ATR = 1.5, 2.25
CANDLE = timedelta(minutes=15)
LOG = "signals.csv"


def get_json(url, params):
    full = url + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(full, timeout=30) as response:
        return json.load(response)


def send(text):
    url = f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN']}/sendMessage"
    get_json(url, {"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": text})


def candles():
    """Closed 15-minute candles, oldest first."""
    data = get_json("https://api.twelvedata.com/time_series", {
        "symbol": "XAU/USD", "interval": "15min", "outputsize": 500,
        "timezone": "UTC", "apikey": os.environ["TWELVE_KEY"]})
    if "values" not in data:
        raise SystemExit("Price feed error: " + data.get("message", str(data)))
    now = datetime.now(timezone.utc)
    out = []
    for v in reversed(data["values"]):
        start = datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        if start + CANDLE <= now:
            out.append((start, float(v["high"]), float(v["low"]), float(v["close"])))
    return out


def ema(values, n):
    out = [values[0]]
    for x in values[1:]:
        out.append(out[-1] + (x - out[-1]) * 2 / (n + 1))
    return out


def rsi(closes, n):
    out, up, down = [50.0], 0.0, 0.0
    for i in range(1, len(closes)):
        change = closes[i] - closes[i - 1]
        weight = min(i, n)
        up += (max(change, 0) - up) / weight
        down += (max(-change, 0) - down) / weight
        out.append(100 - 100 / (1 + up / down) if down else 100.0)
    return out


def main():
    if os.environ.get("TEST") == "true":
        send("Test: your gold signal bot can reach you.")

    bars = candles()
    closes = [b[3] for b in bars]
    fast, slow, strength = ema(closes, FAST), ema(closes, SLOW), rsi(closes, PERIOD)
    print("Latest closed candle:", bars[-1][0], "close", closes[-1])

    seen = set()
    if os.path.exists(LOG):
        with open(LOG) as f:
            seen = {row[0] for row in csv.reader(f) if row}

    now = datetime.now(timezone.utc)
    for i in (len(bars) - 2, len(bars) - 1):   # last two, in case a run was late
        start = bars[i][0]
        key = start.strftime("%Y-%m-%d %H:%M")
        if key in seen or now - (start + CANDLE) > timedelta(minutes=40):
            continue

        side = 0
        if fast[i] > slow[i] and fast[i-1] <= slow[i-1] and 50 < strength[i] < 70:
            side = 1
        elif fast[i] < slow[i] and fast[i-1] >= slow[i-1] and 30 < strength[i] < 50:
            side = -1
        if not side:
            continue

        ranges = [max(bars[j][1], closes[j-1]) - min(bars[j][2], closes[j-1])
                  for j in range(i - PERIOD + 1, i + 1)]
        atr = sum(ranges) / PERIOD
        price = closes[i]
        sl = price - side * SL_ATR * atr
        tp = price + side * TP_ATR * atr
        name = "BUY" if side == 1 else "SELL"

        send(f"{name} GOLD @ {price:.2f}\nStop-loss {sl:.2f}\nTake-profit {tp:.2f}\n"
             f"Candle closed {(start + CANDLE):%H:%M} UTC")
        with open(LOG, "a", newline="") as f:
            csv.writer(f).writerow([key, name, f"{price:.2f}", f"{sl:.2f}", f"{tp:.2f}"])


if __name__ == "__main__":
    main()
