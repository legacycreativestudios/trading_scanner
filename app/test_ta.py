from tradingview_ta import TA_Handler, Interval
import json

def test_fetch():
    handler = TA_Handler(
        symbol="BTCUSDT",
        screener="crypto",
        exchange="BINANCE",
        interval=Interval.INTERVAL_1_MINUTE
    )
    try:
        analysis = handler.get_analysis()
        print(json.dumps(analysis.summary, indent=2))
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    test_fetch()
