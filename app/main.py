from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from tradingview_ta import TA_Handler, Interval, get_multiple_analysis
from typing import Optional
import time
from threading import Lock

MARKET_LOCKS = {
    "crypto": Lock(),
    "forex": Lock(),
    "stocks": Lock()
}
CACHE_TTL = 300 # seconds (5 minutes)

SCAN_CACHE = {
    "crypto": {"timestamp": 0, "pair_results": None},
    "forex": {"timestamp": 0, "pair_results": None},
    "stocks": {"timestamp": 0, "pair_results": None}
}

app = FastAPI(title="TradingView MTF Signal Scanner")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

TIMEFRAMES = {
    "1m":  Interval.INTERVAL_1_MINUTE,
    "5m":  Interval.INTERVAL_5_MINUTES,
    "15m": Interval.INTERVAL_15_MINUTES,
    "1h":  Interval.INTERVAL_1_HOUR,
    "4h":  Interval.INTERVAL_4_HOURS,
    "1d":  Interval.INTERVAL_1_DAY,
    "1w":  Interval.INTERVAL_1_WEEK,
    "1M":  Interval.INTERVAL_1_MONTH,
}

MARKETS = {
    "crypto": {
        "screener": "crypto",
        "exchange": "BINANCE",
        "pairs": [
            "BTCUSDT","ETHUSDT","BNBUSDT","SOLUSDT","XRPUSDT",
            "ADAUSDT","DOGEUSDT","AVAXUSDT","DOTUSDT","LINKUSDT",
            "MATICUSDT","LTCUSDT","UNIUSDT","ATOMUSDT","ETCUSDT",
            "XLMUSDT","NEARUSDT","ALGOUSDT","FILUSDT","AAVEUSDT",
            "SHIBUSDT","ICPUSDT","APTUSDT","ARBUSDT","OPUSDT",
            "INJUSDT","RNDRUSDT","VETUSDT","GRTUSDT","MKRUSDT",
            "STXUSDT","SNXUSDT","THETAUSDT","FTMUSDT","MANAUSDT",
            "SANDUSDT","EOSUSDT","XTZUSDT","CHZUSDT","APEUSDT",
            "CRVUSDT","GALAUSDT","KAVAUSDT","MINAUSDT","GMXUSDT",
            "CFXUSDT","NEOUSDT","IOTAUSDT","PEPEUSDT","SUIUSDT"
        ]
    },
    "forex": {
        "screener": "forex",
        "exchange": "FX_IDC",
        "pairs": [
            "EURUSD","GBPUSD","USDJPY","USDCHF","AUDUSD",
            "USDCAD","NZDUSD","EURGBP","EURJPY","GBPJPY",
            "EURCAD","EURCHF","EURAUD","GBPAUD","GBPCAD",
            "AUDJPY","CADJPY","CHFJPY","NZDJPY","AUDCAD",
            "AUDCHF","CADCHF","NZDCAD","NZDCHF","EURNZD",
            "GBPNZD","USDCNH","USDMXN","USDZAR","USDNOK",
            "USDSEK","USDTRY","USDSGD","USDHKD","USDDKK",
            "USDPLN","USDRUB","EURNOK","EURSEK","EURPLN",
            "EURTRY","GBPCHF","GBPMXN","AUDNZD","CHFNOK",
            "CADNOK","NZDSGD","SGDJPY","HKDJPY","ZARJPY"
        ]
    },
    "stocks": {
        "screener": "america",
        "exchange": "NASDAQ",
        "pairs": [
            "AAPL","MSFT","NVDA","GOOGL","AMZN",
            "META","TSLA","AMD","INTC","NFLX",
            "PYPL","CRM","ADBE","QCOM","AVGO",
            "MU","AMAT","KLAC","LRCX","MRVL",
            "TXN","CSCO","IBM","ORCL","NOW",
            "SNOW","PANW","CRWD","ZS","FTNT",
            "DDOG","NET","PLTR","ROKU","SQ",
            "COIN","HOOD","UBER","LYFT","ABNB",
            "DASH","SPOT","ZM","DOCU","TWLO",
            "SHOP","MELI","SE","BABA","JD"
        ]
    }
}


def generate_summary(timeframes, overall, alignment_score, buy_count, sell_count, neutral_count):
    """Generate a single comprehensive analyst-style summary across all timeframes."""
    SHORT_TF = ["1m", "5m", "15m"]
    MID_TF   = ["1h", "4h"]
    LONG_TF  = ["1d", "1w", "1M"]

    def bias(tfs):
        buys  = sum(1 for tf in tfs if "BUY"  in str(timeframes.get(tf, {}).get("recommendation", "")))
        sells = sum(1 for tf in tfs if "SELL" in str(timeframes.get(tf, {}).get("recommendation", "")))
        if buys > sells: return "bullish"
        if sells > buys: return "bearish"
        return "neutral"

    short_bias = bias(SHORT_TF)
    mid_bias   = bias(MID_TF)
    long_bias  = bias(LONG_TF)
    total_tf   = len(timeframes)

    # Intro based on overall signal
    direction = overall.lower()
    if overall == "STRONG BUY":
        intro = f"All {total_tf} timeframes are in strong bullish agreement, confirming a high-conviction uptrend."
    elif overall == "STRONG SELL":
        intro = f"All {total_tf} timeframes are in strong bearish agreement, confirming a high-conviction downtrend."
    elif overall == "BUY":
        intro = f"The majority of timeframes ({buy_count} of {total_tf}) are pointing upward, establishing a bullish bias."
    elif overall == "SELL":
        intro = f"The majority of timeframes ({sell_count} of {total_tf}) are pointing downward, establishing a bearish bias."
    else:
        intro = f"Timeframes are mixed with no clear dominant direction ({buy_count} bullish, {sell_count} bearish, {neutral_count} neutral)."

    # Structure breakdown
    parts = []
    if short_bias == mid_bias == long_bias:
        parts.append(f"Structure is fully aligned across short, medium, and long-term timeframes — all pointing {short_bias}.")
    else:
        desc = []
        desc.append(f"short-term ({'/'.join(SHORT_TF)}) is {short_bias}")
        desc.append(f"medium-term ({'/'.join(MID_TF)}) is {mid_bias}")
        desc.append(f"long-term ({'/'.join(LONG_TF)}) is {long_bias}")
        parts.append("Structure breakdown: " + ", ".join(desc) + ".")

    # Conflict analysis
    if short_bias != long_bias and short_bias != "neutral" and long_bias != "neutral":
        if overall in ["BUY", "STRONG BUY"]:
            parts.append("Note: Long-term trend is bullish but short-term momentum is pulling back — this may represent a healthy retracement or a potential entry point.")
        elif overall in ["SELL", "STRONG SELL"]:
            parts.append("Note: Long-term trend is bearish but short-term momentum is bouncing — this may represent a relief rally within a larger downtrend.")

    # Alignment commentary
    if alignment_score == 100:
        parts.append(f"With {alignment_score}% alignment, this is the strongest possible confluence signal.")
    elif alignment_score >= 87:
        parts.append(f"At {alignment_score}% alignment, this is a high-conviction setup with very little disagreement across timeframes.")
    elif alignment_score >= 75:
        parts.append(f"At {alignment_score}% alignment, the signal is solid but one or two timeframes are not fully on board yet.")
    else:
        parts.append(f"At only {alignment_score}% alignment, the signal is weak and caution is advised — timeframes are not well-synchronized.")

    return " ".join([intro] + parts)


@app.get("/")
def root():
    return FileResponse("static/index.html")


@app.get("/api/scan")
def scan(
    market: str = Query("crypto", description="Market: crypto, forex, stocks"),
    filter: Optional[str] = Query("all", description="Filter: all, buy, sell, strong_buy, strong_sell"),
    min_alignment: int = Query(0, description="Minimum % of timeframes aligned (0-100)"),
    include_all: bool = Query(False, description="Include all scanned items regardless of filter"),
):
    """Scan a market for MTF signal alignment using batch requests."""
    
    if market not in MARKETS:
        return {"error": f"Unknown market: {market}. Choose from: {list(MARKETS.keys())}"}
    
    config = MARKETS[market]
    pairs = config["pairs"]
    screener = config["screener"]
    exchange = config["exchange"]
    
    # Check cache first
    with MARKET_LOCKS[market]:
        current_time = time.time()
        cache = SCAN_CACHE[market]
        
        if cache["pair_results"] and (current_time - cache["timestamp"] < CACHE_TTL):
            pair_results = cache["pair_results"]
            scan_time_seconds = 0.01  # Fast time for cached results
        else:
            # Initialize fresh results structure
            formatted_pairs = [f"{exchange}:{p}" for p in pairs]
            pair_results = {p: {
                "symbol": p, 
                "timeframes": {}, 
                "buy_count": 0, 
                "sell_count": 0, 
                "neutral_count": 0
            } for p in pairs}
            
            start_time = time.time()
            CHUNK_SIZE = 40
            
            # Fetch data interval by interval
            for tf_name, tf_interval in TIMEFRAMES.items():
                try:
                    for i in range(0, len(formatted_pairs), CHUNK_SIZE):
                        chunk = formatted_pairs[i:i + CHUNK_SIZE]
                        chunk_pairs = pairs[i:i + CHUNK_SIZE]
                        
                        # Sleep 2.5s to avoid TradingView 429 rate limit
                        time.sleep(2.5)
                        
                        batch_data = get_multiple_analysis(
                            screener=screener,
                            interval=tf_interval,
                            symbols=chunk
                        )
                        
                        for p in chunk_pairs:
                            key = f"{exchange}:{p}"
                            analysis = batch_data.get(key)
                            
                            if analysis:
                                summary = analysis.summary
                                rec = summary["RECOMMENDATION"]
                                pair_results[p]["timeframes"][tf_name] = {
                                    "recommendation": rec,
                                    "buy": summary["BUY"],
                                    "sell": summary["SELL"],
                                    "neutral": summary["NEUTRAL"],
                                }
                                if "BUY" in rec: pair_results[p]["buy_count"] += 1
                                elif "SELL" in rec: pair_results[p]["sell_count"] += 1
                                else: pair_results[p]["neutral_count"] += 1
                            else:
                                pair_results[p]["timeframes"][tf_name] = {"recommendation": "ERROR"}
                            
                except Exception as e:
                    print(f"Error fetching {tf_name}: {e}")
                    for p in pairs:
                        if tf_name not in pair_results[p]["timeframes"]:
                            pair_results[p]["timeframes"][tf_name] = {"recommendation": "ERROR", "error": str(e)}
            
            # Update cache
            SCAN_CACHE[market]["pair_results"] = pair_results
            SCAN_CACHE[market]["timestamp"] = time.time()
            scan_time_seconds = round(time.time() - start_time, 2)

    # Post-process results (stateless, does not mutate cached pair_results)
    final_results = []
    total_tf = len(TIMEFRAMES)
    
    for p in pairs:
        res = pair_results[p]
        bc = res["buy_count"]
        sc = res["sell_count"]
        
        # Calculate alignment score
        alignment_score = round((bc / total_tf) * 100) if bc > sc else round((sc / total_tf) * 100)
        
        # Calculate overall signal
        if bc == total_tf: overall = "STRONG BUY"
        elif bc >= total_tf * 0.75: overall = "BUY"
        elif sc == total_tf: overall = "STRONG SELL"
        elif sc >= total_tf * 0.75: overall = "SELL"
        else: overall = "NEUTRAL"
        
        # Check filter matching
        matches = True
        if filter == "strong_buy" and overall != "STRONG BUY": matches = False
        elif filter == "buy" and "BUY" not in overall: matches = False
        elif filter == "strong_sell" and overall != "STRONG SELL": matches = False
        elif filter == "sell" and "SELL" not in overall: matches = False
        elif filter == "trend" and overall not in ["STRONG BUY", "BUY", "STRONG SELL", "SELL"]: matches = False
        elif filter == "strong_trend" and overall not in ["STRONG BUY", "STRONG SELL"]: matches = False
        
        if min_alignment > 0 and alignment_score < min_alignment:
            matches = False
            
        if include_all or matches:
            # Create a shallow copy and add UI-specific fields to avoid mutating cached data
            final_res = res.copy()
            final_res["alignment_score"] = alignment_score
            final_res["overall"] = overall
            final_res["matches_filter"] = matches
            final_res["summary_text"] = generate_summary(
                res["timeframes"], overall, alignment_score,
                res["buy_count"], res["sell_count"], res["neutral_count"]
            )
            final_results.append(final_res)

    # Sort: matching items first, then by alignment score
    final_results.sort(key=lambda x: (x["matches_filter"], x["alignment_score"]), reverse=True)
    
    return {
        "market": market,
        "total_scanned": len(pairs),
        "results_count": len([r for r in final_results if r["matches_filter"]]),
        "total_returned": len(final_results),
        "scan_time_seconds": scan_time_seconds,
        "results": final_results,
    }


@app.get("/api/pair")
def single_pair(
    symbol: str = Query(..., description="Symbol e.g. BTCUSDT"),
    market: str = Query("crypto", description="Market: crypto, forex, stocks"),
):
    """Get detailed MTF analysis for a single pair."""
    if market not in MARKETS:
        return {"error": f"Unknown market: {market}"}
    
    config = MARKETS[market]
    screener = config["screener"]
    exchange = config["exchange"]
    
    result = {"symbol": symbol, "timeframes": {}, "buy_count": 0, "sell_count": 0, "neutral_count": 0}
    
    for tf_name, tf_interval in TIMEFRAMES.items():
        try:
            handler = TA_Handler(symbol=symbol, screener=screener, exchange=exchange, interval=tf_interval)
            analysis = handler.get_analysis()
            summary = analysis.summary
            rec = summary["RECOMMENDATION"]
            result["timeframes"][tf_name] = {
                "recommendation": rec,
                "buy": summary["BUY"],
                "sell": summary["SELL"],
                "neutral": summary["NEUTRAL"],
            }
            if "BUY" in rec: result["buy_count"] += 1
            elif "SELL" in rec: result["sell_count"] += 1
            else: result["neutral_count"] += 1
        except:
            result["timeframes"][tf_name] = {"recommendation": "ERROR"}

    # Calculate overall and alignment for single pair
    bc = result["buy_count"]
    sc = result["sell_count"]
    total_tf = len(TIMEFRAMES)
    alignment_score = round((bc / total_tf) * 100) if bc > sc else round((sc / total_tf) * 100)
    if bc == total_tf: overall = "STRONG BUY"
    elif bc >= total_tf * 0.75: overall = "BUY"
    elif sc == total_tf: overall = "STRONG SELL"
    elif sc >= total_tf * 0.75: overall = "SELL"
    else: overall = "NEUTRAL"
    result["overall"] = overall
    result["alignment_score"] = alignment_score
    result["summary_text"] = generate_summary(
        result["timeframes"], overall, alignment_score,
        bc, sc, result["neutral_count"]
    )
    return result


@app.get("/api/markets")
def get_markets():
    """List available markets and their pairs."""
    return {
        k: {"pairs": v["pairs"], "count": len(v["pairs"])}
        for k, v in MARKETS.items()
    }
