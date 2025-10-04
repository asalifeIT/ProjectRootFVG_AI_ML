import streamlit as st
import requests

st.set_page_config(page_title="FVG AI Trading Dashboard", layout="wide")
st.title("FVG AI News Trading Panel Dashboard")

symbol_list = ["EURUSD", "BTCUSD", "XAUUSD", "ETHUSD", "USDJPY"]
symbol = st.selectbox("Pilih Symbol/Pair:", symbol_list, index=0)
refresh = st.button("Refresh Data 🔄")

def fetch_data(symbol):
    url = f"http://127.0.0.1:5002/panel?symbol={symbol}"
    try:
        resp = requests.get(url, timeout=5)
        if resp.status_code == 200:
            return resp.json()
        else:
            st.error(f"API Error: {resp.status_code}")
            return {}
    except Exception as e:
        st.error(f"Connection error: {e}")
        return {}

if refresh or True:
    data = fetch_data(symbol)
    st.subheader(f"{symbol} Panel (MONITORING ONLY)")
    
    st.metric("ML Signal", data.get('ml_signal', 0))
    st.metric("Risk Score", data.get('risk_score', 0))
    st.metric("Balance", data.get('account_balance', 0))
    st.metric("Positions", data.get('positions', 0))
    
    st.markdown(f"**Last Trade (MT5 Real Execution):** {data.get('last_trade', 'None')}")
    
    st.subheader("News/ML Signals (Decision from Backend)")
    signals = ", ".join(data.get("news_signal", []))
    st.markdown(f"**Last Signal (Python/ML):** {signals if signals else 'No Signal'}")
    
    st.caption("Last Update: " + data.get("custom_stats", {}).get("timestamp", "-"))

    with st.expander("Custom Stats Detail (from backend)", expanded=False):
        st.json(data.get("custom_stats", {}))

st.info("Panel ini hanya melakukan monitoring status akun, signal, dan statistik trading. "
        "Order/eksekusi sepenuhnya dijalankan oleh EA/robot MT5 atau manual, mengikuti sinyal Python jika ingin sinkron.")
