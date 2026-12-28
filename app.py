import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import datetime, timedelta

st.set_page_config(page_title="开盘啦双表强度筛选", layout="wide")
st.title("📊 开盘啦概念板块强度筛选器（双表版）")
st.caption("表1=日内强度前10 | 表2=5日区间强度前10 | 两表独立，填完昨日强度后自动联合筛选高亮")

# ============================================================
# API 配置
# ============================================================
HEADERS = {
    "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 9; SHARK PRS-A0 Build/PQ3A.190605.01141736)",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Accept-Encoding": "gzip",
    "Connection": "Keep-Alive",
}
TODAY_URL = "https://apphwhq.longhuvip.com/w1/api/index.php"
HIS_URL = "https://apphis.longhuvip.com/w1/api/index.php"


# ---------- 表1：日内强度前10（RealRankingInfo） ----------
@st.cache_data(ttl=300, show_spinner="正在拉取今日日内强度前10...")
def fetch_intraday_strength(page_size=50, max_pages=3):
    rows = []
    for idx in range(max_pages):
        payload = {
            "a": "RealRankingInfo", "c": "ZhiShuRanking",
            "Type": "1", "ZSType": "7", "Order": "1",
            "Index": str(idx * page_size), "st": str(page_size),
            "PhoneOSNew": "2",
        }
        try:
            data = requests.post(TODAY_URL, headers=HEADERS, data=payload, timeout=15).json()
        except Exception:
            break
        lst = data.get("list") or []
        if not lst:
            break
        for item in lst:
            if len(item) >= 3 and item[2] is not None:
                try:
                    rows.append({"代码": str(item[0]), "板块名称": str(item[1]), "今日强度": float(item[2])})
                except (TypeError, ValueError):
                    continue
        if len(lst) < page_size:
            break
    if not rows:
        return pd.DataFrame(columns=["代码", "板块名称", "今日强度"])
    df = pd.DataFrame(rows).drop_duplicates(subset=["板块名称"])
    return df.sort_values("今日强度", ascending=False).head(10).reset_index(drop=True)


# ---------- 表2：5日区间强度前10（GetInterviewsByDatePlate） ----------
@st.cache_data(ttl=300, show_spinner="正在拉取5日区间强度前10...")
def fetch_5d_strength(page_size=50, max_pages=3):
    """
    调用开盘啦区间统计接口，获取5日区间强度。
    参数：a=GetInterviewsByDatePlate, c=ZhiShuRanking
    返回字段中 List[1]=板块名称, List[11]=区间强度
    """
    end = datetime.now().date()
    start = end - timedelta(days=7)  # 覆盖5个交易日
    rows = []
    for idx in range(max_pages):
        payload = {
            "a": "GetInterviewsByDatePlate",
            "c": "ZhiShuRanking",
            "StartDate": start.strftime("%Y-%m-%d"),
            "EndDate": end.strftime("%Y-%m-%d"),
            "Type": "1",
            "Order": "1",
            "Index": str(idx * page_size),
            "st": str(page_size),
            "PhoneOSNew": "2",
        }
        try:
            data = requests.post(HIS_URL, headers=HEADERS, data=payload, timeout=15).json()
        except Exception:
            break
        lst = data.get("List") or []
        if not lst:
            break
        for item in lst:
            if len(item) >= 12 and item[11] is not None:
                try:
                    rows.append({"板块名称": str(item[1]), "5日区间强度": float(item[11])})
                except (TypeError, ValueError):
                    continue
        if len(lst) < page_size:
            break
    if not rows:
        return pd.DataFrame(columns=["板块名称", "5日区间强度"])
    df = pd.DataFrame(rows).drop_duplicates(subset=["板块名称"])
    return df.sort_values("5日区间强度", ascending=False).head(10).reset_index(drop=True)


# ============================================================
# 初始化两张独立表
# ============================================================
if "df_intraday" not in st.session_state:
    df_intraday = fetch_intraday_strength()
    if df_intraday.empty:
        st.warning("日内强度API拉取失败，请手动粘贴前10。")
        df_intraday = pd.DataFrame({"代码": [""]*10, "板块名称": [""]*10, "今日强度": [None]*10})
    df_intraday["昨日强度"] = np.nan
    st.session_state.df_intraday = df_intraday

if "df_5d" not in st.session_state:
    df_5d = fetch_5d_strength()
    if df_5d.empty:
        st.warning("5日区间强度API拉取失败，请手动粘贴前10。")
        df_5d = pd.DataFrame({"板块名称": [""]*10, "5日区间强度": [None]*10})
    st.session_state.df_5d = df_5d


# ============================================================
# 表1：日内强度前10（可编辑）
# ============================================================
st.subheader("① 今日日内强度前10（可自由修改/增删行）")
st.info("「今日强度」已由API拉取。请填入「昨日强度」（上一交易日开盘啦日内强度）。")

edited_intraday = st.data_editor(
    st.session_state.df_intraday,
    num_rows="dynamic", use_container_width=True, key="editor_intraday",
    column_config={
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "今日强度": st.column_config.NumberColumn("今日强度（可改）", step=1),
        "昨日强度": st.column_config.NumberColumn("昨日强度（你来填）", step=1),
    },
    hide_index=True,
)

df_intraday = edited_intraday.copy()
df_intraday["板块名称"] = df_intraday["板块名称"].astype(str).str.strip()
df_intraday = df_intraday[df_intraday["板块名称"].notna() & (df_intraday["板块名称"] != "") & (df_intraday["板块名称"] != "None")].copy()
for c in ["今日强度", "昨日强度"]:
    df_intraday[c] = pd.to_numeric(df_intraday[c], errors="coerce")
df_intraday = df_intraday[df_intraday["今日强度"].notna()].copy()
df_intraday["今日排名"] = df_intraday["今日强度"].rank(ascending=False, method="min").astype(int)
df_intraday["差值"] = df_intraday["今日强度"] - df_intraday["昨日强度"]


# ============================================================
# 表2：5日区间强度前10（可编辑）
# ============================================================
st.subheader("② 5日区间强度前10（独立表，可自由修改/增删行）")
st.info("「5日区间强度」已由API拉取。这张表与表1独立，不要求板块一一对应。如果API拉取不全，请从开盘啦APP「多日统计→5日」补充。")

edited_5d = st.data_editor(
    st.session_state.df_5d,
    num_rows="dynamic", use_container_width=True, key="editor_5d",
    column_config={
        "板块名称": st.column_config.TextColumn("板块名称"),
        "5日区间强度": st.column_config.NumberColumn("5日区间强度（可改）", step=1),
    },
    hide_index=True,
)

df_5d = edited_5d.copy()
df_5d["板块名称"] = df_5d["板块名称"].astype(str).str.strip()
df_5d = df_5d[df_5d["板块名称"].notna() & (df_5d["板块名称"] != "") & (df_5d["板块名称"] != "None")].copy()
df_5d["5日区间强度"] = pd.to_numeric(df_5d["5日区间强度"], errors="coerce")
df_5d = df_5d[df_5d["5日区间强度"].notna()].copy()

# 5日排名与第10名门槛
df_5d["5日排名"] = df_5d["5日区间强度"].rank(ascending=False, method="min").astype(int)
five_vals = df_5d["5日区间强度"].sort_values(ascending=False)
threshold_5d_10 = five_vals.iloc[9] if len(five_vals) >= 10 else np.nan


# ============================================================
# 联合筛选与高亮
# ============================================================
st.subheader("③ 筛选门槛（按你的要求预置）")
c1, c2, c3, c4 = st.columns(4)
with c1:
    min_today = st.number_input("今日强度 >", value=1500, step=100)
with c2:
    min_5d = st.number_input("5日区间强度 >", value=5000, step=100)
with c3:
    min_diff = st.number_input("差值 >", value=550, step=50)
with c4:
    max_diff = st.number_input("差值 <", value=6500, step=100)

# 将5日强度按板块名称合并到日内表
df_merged = df_intraday.merge(
    df_5d[["板块名称", "5日区间强度", "5日排名"]],
    on="板块名称", how="left"
)

# 条件
cond_today_rank = df_merged["今日排名"] <= 10
cond_today_val = df_merged["今日强度"] > min_today
cond_diff = (df_merged["差值"] > min_diff) & (df_merged["差值"] < max_diff)

cond_5d_val = df_merged["5日区间强度"] > min_5d
cond_5d_gt10 = (
    df_merged["5日区间强度"] > threshold_5d_10
    if pd.notna(threshold_5d_10)
    else pd.Series(False, index=df_merged.index)
)
cond_has = df_merged["昨日强度"].notna() & df_merged["5日区间强度"].notna()

df_merged["重点关注"] = (
    cond_today_rank & cond_today_val & cond_diff & cond_5d_val & cond_5d_gt10 & cond_has
)


# ============================================================
# 输出
# ============================================================
st.subheader("④ 结果（黄底加粗 = 同时满足全部条件）")
display_cols = ["今日排名", "板块名称", "今日强度", "昨日强度", "差值", "5日区间强度", "5日排名", "重点关注"]
out = df_merged[display_cols].sort_values("今日强度", ascending=False).reset_index(drop=True)

def highlight_row(row):
    if bool(row["重点关注"]):
        return ["background-color: #FFF3CD; color: #B00020; font-weight: bold"] * len(row)
    return [""] * len(row)

styled = out.style.apply(highlight_row, axis=1).format({
    "今日强度": "{:.0f}", "昨日强度": "{:.0f}", "差值": "{:+.0f}",
    "5日区间强度": "{:.0f}", "5日排名": "{:.0f}",
}, na_rep="—")
st.dataframe(styled, use_container_width=True, hide_index=True)

focus = out[out["重点关注"]]
if not focus.empty:
    st.success(f"✅ 满足全部条件：{len(focus)} 个板块")
    st.dataframe(focus, use_container_width=True, hide_index=True)
else:
    st.info("暂无同时满足所有条件的板块。请确认两张表的「昨日强度」和「5日区间强度」已填全。")

st.download_button("⬇️ 下载结果CSV", out.to_csv(index=False).encode("utf-8-sig"), "开盘啦双表筛选结果.csv", "text/csv")