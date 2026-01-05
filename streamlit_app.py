import streamlit as st
import yfinance as yf
import pandas as pd
import pandas_ta as ta
import numpy as np
import plotly.graph_objects as go
from datetime import datetime, timedelta
import time
from twilio.rest import Client
import os

st.set_page_config(page_title="Trading Signals", layout="wide")
st.title('Real-Time Trading Dashboard')

# Sidebar for Twilio config (will use secrets on cloud)
st.sidebar.header('WhatsApp Alerts Configuration')
account_sid = st.sidebar.text_input('Twilio Account SID', value=os.getenv('ACCOUNT_SID', ''))
auth_token = st.sidebar.text_input('Twilio Auth Token', type='password', value=os.getenv('AUTH_TOKEN', ''))
phone_numbers = st.sidebar.text_area('Phone Numbers (comma separated, with +countrycode)', value=os.getenv('PHONE_NUMBERS', ''))
phone_list = [p.strip() for p in phone_numbers.split(',') if p.strip()]

markets = {
    'DXY': '^DXY',
    'Crude Oil': 'CL=F',
    'Nasdaq Futures': 'NQ=F',
    'S&P 500': '^GSPC',
    'EUR/USD': 'EURUSD=X',
    'USD/CHF': 'CHF=X',
    'Gold': 'GC=F'
}

@st.cache_data(ttl=60)
def fetch_data(symbol, period, interval):
    try:
        df = yf.download(symbol, period=period, interval=interval, progress=False)
        return df if not df.empty else pd.DataFrame()
    except:
        return pd.DataFrame()

def calculate_indicators(df_daily, df_weekly, df_monthly, df_1h, symbol):
    if len(df_daily) < 2:
        return None
    
    H = df_daily['High'].iloc[-2]
    L = df_daily['Low'].iloc[-2]
    C = df_daily['Close'].iloc[-2]
    
    P = (H + L + C) / 3
    BC = (H + L) / 2
    TC = P - BC + P
    R3 = H + 2 * (P - L)
    R2 = P + H - L
    R1 = P * 2 - L
    S1 = P * 2 - H
    S2 = P - (H - L)
    S3 = L - 2 * (H - P)
    
    range_val = H - L
    pLevel = (H + L + C) / 3
    r3Level = C + range_val * 1.1 / 4.0
    s3Level = C - range_val * 1.1 / 4.0
    
    rsi_grandfather = ta.rsi(df_monthly['Close'], length=14).iloc[-1] if not df_monthly.empty else np.nan
    rsi_father = ta.rsi(df_weekly['Close'], length=14).iloc[-1] if not df_weekly.empty else np.nan
    rsi_son = ta.rsi(df_daily['Close'], length=14).iloc[-1] if not df_daily.empty else np.nan
    
    grandfather_cond = rsi_grandfather > 70
    father_cond = rsi_father > 70
    son_buy_cond = 40 <= rsi_son <= 45
    buy_signal_multi = grandfather_cond and father_cond and son_buy_cond
    son_sell_cond = rsi_son > 70
    sell_signal_multi = son_sell_cond
    
    daily_rsi_series = ta.rsi(df_daily['Close'], length=14)
    daily_rsi = daily_rsi_series.iloc[-1]
    prev_daily_rsi = daily_rsi_series.iloc[-2] if len(daily_rsi_series) > 1 else np.nan
    buy_rsi_cross = daily_rsi > 30 and (np.isnan(prev_daily_rsi) or prev_daily_rsi <= 30)
    sell_rsi_cross = daily_rsi < 70 and prev_daily_rsi >= 70
    
    buy_signal = buy_signal_multi or buy_rsi_cross
    sell_signal = sell_signal_multi or sell_rsi_cross
    
    ema_length = 20
    ema_1h = ta.ema(df_1h['Close'], length=ema_length).iloc[-1] if not df_1h.empty else np.nan
    df_4h = df_1h.resample('4H').agg({'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last'}) if not df_1h.empty else pd.DataFrame()
    ema_4h = ta.ema(df_4h['Close'], length=ema_length).iloc[-1] if not df_4h.empty else np.nan
    ema_1d = ta.ema(df_daily['Close'], length=ema_length).iloc[-1] if not df_daily.empty else np.nan
    
    base_price = df_daily['Close'].iloc[-2]
    spacing = 0.250
    lines = [base_price + i * spacing for i in range(-5, 6)]
    
    current_price = df_1h['Close'].iloc[-1] if not df_1h.empty else np.nan
    
    return {
        'Current Price': current_price,
        'CPR': {'P': P, 'BC': BC, 'TC': TC},
        'Floor Pivots': {'R1': R1, 'R2': R2, 'R3': R3, 'S1': S1, 'S2': S2, 'S3': S3},
        'Camarilla': {'P': pLevel, 'R3': r3Level, 'S3': s3Level},
        'RSI': {'Monthly': rsi_grandfather, 'Weekly': rsi_father, 'Daily': rsi_son},
        'EMAs': {'1H': ema_1h, '4H': ema_4h, '1D': ema_1d},
        '250 Lines': lines,
        'Signals': {'Buy': buy_signal, 'Sell': sell_signal},
        'Daily RSI': daily_rsi
    }

def send_signal(message, phone_list, account_sid, auth_token):
    if not account_sid or not auth_token or not phone_list:
        return
    try:
        client = Client(account_sid, auth_token)
        for phone in phone_list:
            client.messages.create(
                from_='whatsapp:+14155238886',
                body=message,
                to=f'whatsapp:{phone}'
            )
    except:
        pass

placeholder = st.empty()
previous_signals = {sym: {'Buy': False, 'Sell': False} for sym in markets.keys()}

while True:
    with placeholder.container():
        for name, symbol in markets.items():
            with st.container():
                col1, col2 = st.columns([1, 2])
                with col1:
                    st.subheader(name)
                    df_1h = fetch_data(symbol, '5d', '60m')
                    df_daily = fetch_data(symbol, '1mo', '1d')
                    df_weekly = fetch_data(symbol, '1y', '1wk')
                    df_monthly = fetch_data(symbol, '5y', '1mo')
                    indicators = calculate_indicators(df_daily, df_weekly, df_monthly, df_1h, symbol)
                    if indicators:
                        st.metric("Price", f"{indicators['Current Price']:.4f}" if not np.isnan(indicators['Current Price']) else "N/A")
                        st.write("**CPR**:", indicators['CPR'])
                        st.write("**Pivots**:", indicators['Floor Pivots'])
                        st.write("**Camarilla**:", indicators['Camarilla'])
                        st.write("**RSI**:", indicators['RSI'])
                        if indicators['Signals']['Buy']:
                            st.success("BUY SIGNAL")
                        if indicators['Signals']['Sell']:
                            st.error("SELL SIGNAL")
                
                with col2:
                    if not df_1h.empty:
                        fig = go.Figure(data=[go.Candlestick(x=df_1h.index, open=df_1h['Open'], high=df_1h['High'], low=df_1h['Low'], close=df_1h['Close'])])
                        for lvl in [indicators['CPR']['P'], indicators['CPR']['BC'], indicators['CPR']['TC']]:
                            fig.add_hline(y=lvl, line_dash="dash", line_color="blue")
                        for lvl in indicators['Floor Pivots'].values():
                            fig.add_hline(y=lvl, line_dash="dot", line_color="purple")
                        fig.add_hline(y=indicators['Camarilla']['R3'], line_color="red")
                        fig.add_hline(y=indicators['Camarilla']['S3'], line_color="green")
                        fig.update_layout(height=500, title=f"{name} Chart")
                        st.plotly_chart(fig, use_container_width=True)
            
            curr_buy = indicators['Signals']['Buy'] if indicators else False
            curr_sell = indicators['Signals']['Sell'] if indicators else False
            prev = previous_signals[name]
            if curr_buy and not prev['Buy']:
                send_signal(f"BUY SIGNAL - {name}", phone_list, account_sid, auth_token)
            if curr_sell and not prev['Sell']:
                send_signal(f"SELL SIGNAL - {name}", phone_list, account_sid, auth_token)
            previous_signals[name] = {'Buy': curr_buy, 'Sell': curr_sell}
    
    time.sleep(60)
    st.rerun()