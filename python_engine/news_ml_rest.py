from flask import Flask, request, jsonify
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import MetaTrader5 as mt5
import requests
from typing import List, Dict
import traceback
import time
import hashlib
from functools import wraps

app = Flask(__name__)

# ===============================
# REQUEST DEDUPLICATION CACHE
# ===============================
REQUEST_CACHE = {}
CACHE_DURATION = 2  # seconds

def deduplicate_requests(f):
    """Decorator to prevent duplicate requests within CACHE_DURATION"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Create cache key from request parameters
        symbol = request.args.get('symbol', 'EURUSD')
        cache_key = f"{symbol}_{int(time.time() / CACHE_DURATION)}"
        
        # Check if identical request was processed recently
        if cache_key in REQUEST_CACHE:
            cached_time, cached_response = REQUEST_CACHE[cache_key]
            if time.time() - cached_time < CACHE_DURATION:
                print(f"⚡ Returning cached response for {symbol}")
                return cached_response
        
        # Process new request
        response = f(*args, **kwargs)
        REQUEST_CACHE[cache_key] = (time.time(), response)
        
        # Clean old cache entries
        current_time = time.time()
        expired_keys = [k for k, (t, _) in REQUEST_CACHE.items() if current_time - t > CACHE_DURATION * 2]
        for k in expired_keys:
            del REQUEST_CACHE[k]
        
        return response
    return decorated_function

# ===============================
# API GRATIS
# ===============================
FREE_APIS = {
    'finnhub': {'url': 'https://finnhub.io/api/v1', 'key': 'ctcafbpr01ql82r06j40ctcafbpr01ql82r06j4g', 'limit': 60},
    'coingecko': {'url': 'https://api.coingecko.com/api/v3', 'key': None, 'limit': None},
    'exchangerate': {'url': 'https://api.exchangerate-api.com/v4/latest', 'key': None, 'limit': 1500}
}

# Initialize MT5 with retry
MT5_INITIALIZED = False
MT5_LOCK = False

def init_mt5():
    global MT5_INITIALIZED, MT5_LOCK
    
    # Prevent concurrent initialization
    if MT5_LOCK:
        print("⏳ MT5 initialization in progress...")
        timeout = 5
        start = time.time()
        while MT5_LOCK and time.time() - start < timeout:
            time.sleep(0.1)
    
    if not MT5_INITIALIZED:
        MT5_LOCK = True
        try:
            if mt5.initialize():
                MT5_INITIALIZED = True
                print("✅ MT5 initialized successfully")
                time.sleep(1)
                return True
            else:
                error = mt5.last_error()
                print(f"⚠️ MT5 initialization failed: {error}")
                return False
        except Exception as e:
            print(f"⚠️ MT5 initialization exception: {e}")
            return False
        finally:
            MT5_LOCK = False
    return True

init_mt5()

# ===============================
# SYMBOL FINDER - AUTO DETECT FORMAT
# ===============================
def find_correct_symbol(base_symbol: str) -> str:
    """Find the correct symbol format in MT5"""
    if not MT5_INITIALIZED:
        return base_symbol
    
    variations = [
        base_symbol,
        base_symbol + 'm',
        base_symbol + '.m',
        base_symbol + '.',
        base_symbol + 'i',
        base_symbol + '.raw',
    ]
    
    for variant in variations:
        symbol_info = mt5.symbol_info(variant)
        if symbol_info is not None:
            if not symbol_info.visible:
                if mt5.symbol_select(variant, True):
                    print(f"✅ Symbol enabled in Market Watch: {variant}")
            print(f"✅ Found symbol format: {variant}")
            return variant
    
    print(f"⚠️ Symbol not found, using original: {base_symbol}")
    return base_symbol

# ===============================
# ATR & SL/TP Dinamis
# ===============================
def detect_market_type(symbol: str) -> str:
    """Deteksi tipe market dari symbol"""
    symbol = symbol.upper().replace('M', '').replace('.', '')
    
    crypto_keywords = ['BTC', 'ETH', 'LTC', 'XRP', 'ADA', 'DOT', 'DOGE', 'USDT', 'BNB', 'SOL']
    if any(crypto in symbol for crypto in crypto_keywords):
        return 'CRYPTO'
    
    metal_keywords = ['XAU', 'XAG', 'GOLD', 'SILVER', 'PLATINUM', 'PALLADIUM']
    if any(metal in symbol for metal in metal_keywords):
        return 'METAL'
    
    return 'FOREX'

def calculate_atr(df: pd.DataFrame, window=14) -> float:
    """Calculate Average True Range"""
    try:
        if len(df) < window + 1:
            return 0.0
        
        high_low = df['high'] - df['low']
        high_close = (df['high'] - df['close'].shift()).abs()
        low_close = (df['low'] - df['close'].shift()).abs()
        
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        atr = tr.rolling(window).mean()
        last_atr = atr.iloc[-1]
        
        return float(last_atr) if not np.isnan(last_atr) else 0.0
    except Exception as e:
        print(f"❌ ATR calculation error: {e}")
        return 0.0

def determine_sl_tp(symbol: str, df: pd.DataFrame, entry_price: float) -> dict:
    """Determine SL/TP based on ATR"""
    atr_value = calculate_atr(df)
    
    if "BTC" in symbol or "ETH" in symbol:
        multiplier = 2.5
    elif "XAU" in symbol:
        multiplier = 2.0
    else:
        multiplier = 1.5
    
    sl_dist = atr_value * multiplier
    tp_dist = atr_value * (multiplier * 1.5)
    
    return {
        "atr": round(atr_value, 5),
        "sl_distance": round(sl_dist, 5),
        "tp_distance": round(tp_dist, 5),
        "entry_price": round(entry_price, 5)
    }

def get_mt5_data(symbol: str) -> Dict:
    """Get MT5 data with improved error handling and symbol auto-detection"""
    data = {
        'balance': 0.0,
        'positions': 0,
        'last_trade': 'None',
        'price': 0.0,
        'indicators': {},
        'error': None,
        'actual_symbol': symbol
    }
    
    if not init_mt5():
        data['error'] = "MT5 not initialized"
        print("⚠️ MT5 not initialized")
        return data
    
    try:
        actual_symbol = find_correct_symbol(symbol)
        data['actual_symbol'] = actual_symbol
        
        account_info = mt5.account_info()
        if account_info:
            data['balance'] = account_info.balance
            print(f"✅ Account balance: ${account_info.balance:.2f}")
        else:
            print(f"⚠️ Could not get account info: {mt5.last_error()}")
        
        positions = mt5.positions_get(symbol=actual_symbol)
        if positions is not None:
            data['positions'] = len(positions)
            print(f"✅ Open positions for {actual_symbol}: {len(positions)}")
        
        timeframes = [
            (mt5.TIMEFRAME_M15, "M15"),
            (mt5.TIMEFRAME_M5, "M5"),
            (mt5.TIMEFRAME_M1, "M1"),
            (mt5.TIMEFRAME_H1, "H1"),
        ]
        
        rates = None
        used_timeframe = None
        
        for tf, tf_name in timeframes:
            print(f"🔄 Trying timeframe {tf_name} for {actual_symbol}...")
            rates = mt5.copy_rates_from_pos(actual_symbol, tf, 0, 100)
            if rates is not None and len(rates) > 0:
                used_timeframe = tf_name
                print(f"✅ Got {len(rates)} bars from {tf_name}")
                break
            else:
                error = mt5.last_error()
                print(f"⚠️ Failed {tf_name}: {error}")
        
        if rates is not None and len(rates) > 0:
            df = pd.DataFrame(rates)
            df['time'] = pd.to_datetime(df['time'], unit='s')
            data['price'] = float(df['close'].iloc[-1])
            data['indicators'] = calculate_indicators(df)
            data['timeframe'] = used_timeframe
            print(f"✅ Current price: {data['price']:.5f} (from {used_timeframe})")
        else:
            print(f"🔄 Trying tick data for {actual_symbol}...")
            tick = mt5.symbol_info_tick(actual_symbol)
            if tick:
                data['price'] = tick.bid
                data['indicators'] = get_minimal_indicators()
                print(f"✅ Got tick price: {tick.bid:.5f}")
            else:
                print(f"❌ Could not get any price data for {actual_symbol}")
                data['error'] = f"No price data available for {actual_symbol}"
        
        try:
            history = mt5.history_deals_get(
                datetime.now() - timedelta(days=7),
                datetime.now()
            )
            if history and len(history) > 0:
                last = history[-1]
                trade_type = "BUY" if last.type == 0 else "SELL"
                data['last_trade'] = f"{trade_type} @{last.price:.5f}"
                print(f"✅ Last trade: {data['last_trade']}")
        except Exception as e:
            print(f"⚠️ Could not get trade history: {e}")
            
    except Exception as e:
        error_msg = f"MT5 Error: {str(e)}"
        print(f"❌ {error_msg}")
        print(traceback.format_exc())
        data['error'] = error_msg
    
    return data

def get_minimal_indicators() -> Dict:
    """Return minimal indicator set when historical data not available"""
    return {
        'rsi': 50.0,
        'sma_20': 0.0,
        'sma_50': 0.0,
        'macd': 0.0,
        'atr': 0.0,
        'volatility': 0.0
    }

def calculate_indicators(df: pd.DataFrame) -> Dict:
    """Calculate technical indicators with error handling"""
    indicators = {
        'rsi': 50.0,
        'sma_20': 0.0,
        'sma_50': 0.0,
        'macd': 0.0,
        'atr': 0.0,
        'volatility': 0.0
    }
    
    try:
        if len(df) < 50:
            print(f"⚠️ Limited data for indicators ({len(df)} bars)")
            if len(df) >= 14:
                delta = df['close'].diff()
                gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
                loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
                rs = gain / loss
                rsi_value = 100 - (100 / (1 + rs.iloc[-1]))
                indicators['rsi'] = float(rsi_value) if not np.isnan(rsi_value) else 50.0
            
            if len(df) >= 20:
                sma_20 = df['close'].rolling(20).mean().iloc[-1]
                indicators['sma_20'] = float(sma_20) if not np.isnan(sma_20) else float(df['close'].iloc[-1])
            
            return indicators
        
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        rsi_value = 100 - (100 / (1 + rs.iloc[-1]))
        indicators['rsi'] = float(rsi_value) if not np.isnan(rsi_value) else 50.0
        
        sma_20 = df['close'].rolling(20).mean().iloc[-1]
        sma_50 = df['close'].rolling(50).mean().iloc[-1]
        indicators['sma_20'] = float(sma_20) if not np.isnan(sma_20) else float(df['close'].iloc[-1])
        indicators['sma_50'] = float(sma_50) if not np.isnan(sma_50) else float(df['close'].iloc[-1])
        
        ema_12 = df['close'].ewm(span=12, adjust=False).mean()
        ema_26 = df['close'].ewm(span=26, adjust=False).mean()
        macd = (ema_12 - ema_26).iloc[-1]
        indicators['macd'] = float(macd) if not np.isnan(macd) else 0.0
        
        atr = calculate_atr(df)
        indicators['atr'] = atr
        
        volatility = df['close'].pct_change().std() * 100
        indicators['volatility'] = float(volatility) if not np.isnan(volatility) else 0.0
        
        print(f"✅ Indicators: RSI={indicators['rsi']:.2f}, MACD={indicators['macd']:.5f}, ATR={indicators['atr']:.5f}")
        
    except Exception as e:
        print(f"❌ Indicator calculation error: {e}")
        print(traceback.format_exc())
    
    return indicators

# ===============================
# SENTIMEN + NEWS + ML + RISK
# ===============================
def get_market_sentiment(symbol: str, market_type: str) -> Dict:
    """Get market sentiment with timeout and error handling"""
    sentiment_data = {
        'sentiment': 'neutral',
        'score': 0.5,
        'volatility': 0,
        'trend': 'sideways',
        'social_volume': 0,
        'price_change_24h': 0
    }
    
    try:
        if market_type == 'CRYPTO':
            sentiment_data = get_crypto_sentiment(symbol)
        elif market_type == 'METAL':
            sentiment_data = get_metal_sentiment(symbol)
        else:
            sentiment_data = get_forex_sentiment(symbol)
    except Exception as e:
        print(f"⚠️ Sentiment API Error: {e}")
    
    return sentiment_data

def get_crypto_sentiment(symbol: str) -> Dict:
    """Get crypto sentiment from CoinGecko"""
    sentiment = {
        'sentiment': 'neutral',
        'score': 0.5,
        'volatility': 0,
        'trend': 'sideways',
        'social_volume': 0,
        'price_change_24h': 0
    }
    
    try:
        crypto_symbol = symbol.replace('USD', '').replace('USDT', '').replace('M', '').replace('.', '').lower()
        crypto_map = {
            'btc': 'bitcoin', 'eth': 'ethereum', 'ltc': 'litecoin',
            'xrp': 'ripple', 'ada': 'cardano', 'dot': 'polkadot',
            'doge': 'dogecoin', 'bnb': 'binancecoin', 'sol': 'solana'
        }
        
        crypto_id = crypto_map.get(crypto_symbol, crypto_symbol)
        url = f"https://api.coingecko.com/api/v3/coins/{crypto_id}"
        response = requests.get(url, timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            price_change_24h = data.get('market_data', {}).get('price_change_percentage_24h', 0)
            price_change_7d = data.get('market_data', {}).get('price_change_percentage_7d', 0)
            
            sentiment['price_change_24h'] = price_change_24h
            
            if price_change_24h > 5:
                sentiment['sentiment'] = 'bullish'
                sentiment['score'] = 0.8
            elif price_change_24h > 2:
                sentiment['sentiment'] = 'slightly_bullish'
                sentiment['score'] = 0.65
            elif price_change_24h < -5:
                sentiment['sentiment'] = 'bearish'
                sentiment['score'] = 0.2
            elif price_change_24h < -2:
                sentiment['sentiment'] = 'slightly_bearish'
                sentiment['score'] = 0.35
            
            sentiment['volatility'] = abs(price_change_24h)
            sentiment['trend'] = 'bullish' if price_change_7d > 0 else 'bearish'
            sentiment['social_volume'] = data.get('community_data', {}).get('twitter_followers', 0)
            
            print(f"✅ CoinGecko: {crypto_id} | 24h: {price_change_24h:.2f}% | Sentiment: {sentiment['sentiment']}")
        else:
            print(f"⚠️ CoinGecko API returned status {response.status_code}")
            
    except requests.exceptions.Timeout:
        print("⚠️ CoinGecko API timeout")
    except Exception as e:
        print(f"❌ CoinGecko Error: {e}")
    
    return sentiment

def get_metal_sentiment(symbol: str) -> Dict:
    return {
        'sentiment': 'neutral', 'score': 0.5, 'volatility': 0,
        'trend': 'sideways', 'social_volume': 0, 'price_change_24h': 0
    }

def get_forex_sentiment(symbol: str) -> Dict:
    return {
        'sentiment': 'neutral', 'score': 0.5, 'volatility': 0.5,
        'trend': 'sideways', 'social_volume': 0, 'price_change_24h': 0
    }

def get_news_signals(symbol: str, market_type: str, sentiment_data: Dict) -> List[str]:
    """Generate trading signals from news/sentiment"""
    signals = []
    score = sentiment_data.get('score', 0.5)
    
    if score > 0.70:
        signals.extend(['STRONG_BUY', 'bullish'])
    elif score > 0.60:
        signals.extend(['BUY', 'bullish'])
    elif score < 0.30:
        signals.extend(['STRONG_SELL', 'bearish'])
    elif score < 0.40:
        signals.extend(['SELL', 'bearish'])
    else:
        signals.append('NEUTRAL')
    
    if market_type == 'CRYPTO':
        if sentiment_data.get('social_volume', 0) > 100000:
            signals.append('high_social')
        if abs(sentiment_data.get('price_change_24h', 0)) > 5:
            signals.append('high_volatility')
    
    return signals

def calculate_ml_score(mt5_data: Dict, sentiment_data: Dict, market_type: str) -> float:
    """Calculate ML-based trading score"""
    score = 0.5
    indicators = mt5_data.get('indicators', {})
    
    macd = indicators.get('macd', 0)
    score += 0.05 if macd > 0 else -0.05
    
    sma_20 = indicators.get('sma_20', 0)
    sma_50 = indicators.get('sma_50', 0)
    if sma_20 and sma_50:
        score += 0.10 if sma_20 > sma_50 else -0.10
    
    rsi = indicators.get('rsi', 50)
    if rsi < 30:
        score += 0.20
    elif rsi < 40:
        score += 0.10
    elif rsi > 70:
        score -= 0.20
    elif rsi > 60:
        score -= 0.10
    
    sentiment_score = sentiment_data.get('score', 0.5)
    score = score * 0.7 + sentiment_score * 0.3
    
    if market_type == 'CRYPTO':
        volatility = indicators.get('volatility', 0)
        if volatility > 3:
            score *= 0.95
    
    return max(0.0, min(1.0, score))

def calculate_risk_score(mt5_data: Dict) -> float:
    """Calculate risk score"""
    positions = mt5_data.get('positions', 0)
    volatility = mt5_data.get('indicators', {}).get('volatility', 0)
    
    risk = 0.10
    
    if positions > 5:
        risk += 0.15
    elif positions > 3:
        risk += 0.10
    elif positions > 1:
        risk += 0.05
    
    if volatility > 3:
        risk += 0.10
    elif volatility > 2:
        risk += 0.05
    
    return min(risk, 0.5)

# ===========================
# ENDPOINTS
# ===========================
@app.route('/panel', methods=['GET', 'POST'])
@deduplicate_requests
def panel():
    """Main trading analysis endpoint with deduplication"""
    try:
        symbol = request.args.get('symbol', 'EURUSD')
        market_type = detect_market_type(symbol)
        
        print(f"\n{'='*60}")
        print(f"🔍 Analyzing {symbol} ({market_type})")
        print(f"{'='*60}")
        
        mt5_data = get_mt5_data(symbol)
        sentiment_data = get_market_sentiment(symbol, market_type)
        ml_score = calculate_ml_score(mt5_data, sentiment_data, market_type)
        news_signals = get_news_signals(symbol, market_type, sentiment_data)
        risk_score = calculate_risk_score(mt5_data)
        
        # Get SL/TP
        actual_symbol = mt5_data.get('actual_symbol', symbol)
        rates = mt5.copy_rates_from_pos(actual_symbol, mt5.TIMEFRAME_M15, 0, 100)
        
        if rates is not None and len(rates) > 0:
            df = pd.DataFrame(rates)
            entry_price = df['close'].iloc[-1]
            sltp = determine_sl_tp(symbol, df, entry_price)
        else:
            entry_price = mt5_data.get('price', 0)
            sltp = {
                "atr": 0, "sl_distance": 0,
                "tp_distance": 0, "entry_price": entry_price
            }
        
        response = {
            "ml_signal": round(ml_score, 4),
            "news_signal": news_signals,
            "account_balance": mt5_data.get('balance', 0.0),
            "risk_score": round(risk_score, 4),
            "positions": mt5_data.get('positions', 0),
            "last_trade": mt5_data.get('last_trade', 'None'),
            "custom_stats": {
                "timestamp": datetime.now().isoformat(),
                "symbol": symbol,
                "actual_symbol": actual_symbol,
                "market_type": market_type,
                "sentiment": sentiment_data.get('sentiment', 'neutral'),
                "sentiment_score": sentiment_data.get('score', 0.5),
                "volatility": sentiment_data.get('volatility', 0),
                "trend": sentiment_data.get('trend', 'sideways'),
                "price_change_24h": sentiment_data.get('price_change_24h', 0),
                "current_price": mt5_data.get('price', 0),
                "rsi": mt5_data.get('indicators', {}).get('rsi', 50),
                "macd": mt5_data.get('indicators', {}).get('macd', 0),
                "atr": sltp["atr"],
                "sl_distance": sltp["sl_distance"],
                "tp_distance": sltp["tp_distance"],
                "entry_price": sltp["entry_price"],
                "timeframe": mt5_data.get('timeframe', 'N/A')
            }
        }
        
        print(f"📊 ML Score: {ml_score:.4f}")
        print(f"📰 Signals: {news_signals}")
        print(f"💭 Sentiment: {sentiment_data.get('sentiment')} ({sentiment_data.get('score'):.2f})")
        print(f"⚠️ Risk: {risk_score:.2%}")
        print(f"{'='*60}\n")
        
        return jsonify(response)
        
    except Exception as e:
        error_msg = f"Panel error: {str(e)}"
        print(f"❌ {error_msg}")
        print(traceback.format_exc())
        return jsonify({"error": error_msg}), 500

@app.route('/symbol_list', methods=['GET'])
def symbol_list():
    """Get list of available symbols"""
    if not init_mt5():
        return jsonify({"error": "MT5 not initialized"}), 500
    
    try:
        symbols = mt5.symbols_get()
        result = []
        if symbols:
            for sym in symbols:
                if getattr(sym, "visible", True):
                    result.append({
                        "name": sym.name,
                        "description": getattr(sym, "description", ""),
                        "path": getattr(sym, "path", "")
                    })
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint"""
    return jsonify({
        "status": "running",
        "mt5_initialized": MT5_INITIALIZED,
        "timestamp": datetime.now().isoformat(),
        "cache_size": len(REQUEST_CACHE)
    })

if __name__ == '__main__':
    print("=" * 60)
    print("🚀 Trading API v2.4 - Deduplication + Race Protection")
    print("=" * 60)
    print("📊 Features:")
    print("  ✅ Request deduplication (2s cache)")
    print("  ✅ MT5 initialization lock (prevent concurrent)")
    print("  ✅ Auto symbol format detection")
    print("  ✅ Multi-timeframe fallback")
    print("  ✅ Enhanced error handling")
    print("✅ Server: http://127.0.0.1:5002")
    print("📍 Endpoints: /panel, /symbol_list, /health")
    print("=" * 60)
    
    app.run(host='127.0.0.1', port=5002, debug=True, threaded=True)
