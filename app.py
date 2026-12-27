# app.py
import streamlit as st
import requests
import pandas as pd
from datetime import datetime, timedelta

TODAY_URL = "https://apphwhq.longhuvip.com/w1/api/index.php"
HIST_URL  = "https://apphis.longhuvip.com/w1/api/index.php"

def fetch_strength(date_str: str, is_today: bool = False, page_size: int = 200):
    """拉取指定日期的全部板块强度数据（分页获取）"""
    url = TODAY_URL if is_today else HIST_URL
    all_rows = []
    index = 0
    while True:
        payload = {
            "a": "RealRankingInfo",
            "c": "ZhiShuRanking",
            "Date": date_str,
            "Type": "1",
            "Order": "1",
            "ZSType": "7",
            "Index": str(index),
            "st": str(page_size),
        }
        try:
            r = requests.post(url, data=payload, timeout=15)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            st.warning(f"请求 {date_str} 第 {index} 页失败: {e}")
            break
        rows = data.get("list", [])
        if not rows:
            break
        all_rows.extend(rows)
        if len(rows) < page_size:
            break
        index += page_size
    # 只保留概念板块（代码以 8010–8018 开头，可根据需要调整）
    concept_rows = [r for r in all_rows if str(r[0]).startswith(tuple("8010 8011 8012 8013 8014 8015 8016 8017 8018".split()))]
    if not concept_rows:
        concept_rows = all_rows  # 兜底：如果前缀过滤为空，返回全部
    df = pd.DataFrame(concept_rows, columns=[f"col{i}" for i in range(len(concept_rows[0]))])
    df = df.rename(columns={"col0": "code", "col1": "name", "col2": "strength"})
    df["strength"] = pd.to_numeric(df["strength"], errors="coerce")
    df["date"] = date_str
    return df[["code", "name", "strength", "date"]]

# ---------- 页面 ----------
st.set_page_config(page_title="开盘啦强度差值排名", layout="wide")
st.title("开盘啦概念板块 · 两日强度差值排名")

today_str = datetime.now().strftime("%Y-%m-%d")
default_yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

col1, col2 = st.columns(2)
date_today = col1.text_input("今日日期", value=today_str)
date_yesterday = col2.text_input("昨日日期", value=default_yesterday)

if st.button("计算差值排名", type="primary"):
    with st.spinner("拉取今日数据…"):
        df_today = fetch_strength(date_today, is_today=True)
    with st.spinner("拉取昨日数据…"):
        df_yesterday = fetch_strength(date_yesterday, is_today=False)

    if df_today.empty or df_yesterday.empty:
        st.error("数据拉取为空，请检查日期或接口可用性。")
        st.stop()

    merged = pd.merge(
        df_today[["code", "name", "strength"]],
        df_yesterday[["code", "strength"]],
        on="code", suffixes=("_today", "_yesterday"), how="outer"
    )
    merged["name"] = merged["name"].fillna("")
    # 若某一日缺失，强度记为 0（或 NaN，按需调整）
    merged["strength_today"] = merged["strength_today"].fillna(0)
    merged["strength_yesterday"] = merged["strength_yesterday"].fillna(0)
    merged["差值"] = merged["strength_today"] - merged["strength_yesterday"]
    merged = merged.sort_values("差值", ascending=False).reset_index(drop=True)
    merged.index += 1  # 排名从 1 开始

    st.subheader("差值排名（今日 − 昨日）")
    st.dataframe(
        merged[["name", "code", "strength_today", "strength_yesterday", "差值"]],
        use_container_width=True,
        column_config={
            "差值": st.column_config.NumberColumn(format="%.0f"),
            "strength_today": st.column_config.NumberColumn(format="%.0f"),
            "strength_yesterday": st.column_config.NumberColumn(format="%.0f"),
        }
    )
    st.caption("差值 = 今日强度 − 昨日强度；正值越大表示强度上升越明显。")
