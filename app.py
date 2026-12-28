import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import datetime, timedelta, date

# ==================== 开盘啦接口配置（保留原代码结构） ====================
DOMAINS = [
    "https://apphwhq.longhuvip.com/w1/api/index.php",
    "https://apphis.longhuvip.com/w1/api/index.php",
    "https://apphq.longhuvip.com/w1/api/index.php",
]

COMMON_HEADERS = {
    "User-Agent": "lhb/5.17.5 (Android_12; Xiaomi; 2201123C; 5.17.5)",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "Keep-Alive",
}

def _to_float(val):
    try:
        if val is None or (isinstance(val, float) and np.isnan(val)):
            return np.nan
        return float(val)
    except Exception:
        return np.nan

def _clean_code(val):
    if val is None:
        return ""
    return str(val).strip()

def _clean_name(val):
    if val is None:
        return ""
    return str(val).strip()

def _normalize_df(rows):
    if not rows:
        return pd.DataFrame(columns=["code", "name", "strength"])
    df = pd.DataFrame(rows, columns=["code", "name", "strength"])
    df["code"] = df["code"].map(_clean_code)
    df["name"] = df["name"].map(_clean_name)
    df["strength"] = df["strength"].map(_to_float)
    df = df[df["name"] != ""].dropna(subset=["strength"]).copy()
    return df

# ==================== 1. 获取单日概念板块强度（原代码核心） ====================
@st.cache_data(ttl=300, show_spinner=False)
def fetch_strength(date_str, page_size=30, max_pages=35):
    all_rows = []
    for domain in DOMAINS:
        all_rows = []
        for page in range(max_pages):
            index = page * page_size
            payload = {
                "a": "RealRankingInfo",
                "c": "ZhiShuRanking",
                "Date": date_str,
                "Type": "1",
                "Order": "1",
                "ZSType": "2",
                "Index": str(index),
                "st": str(page_size),
                "apiv": "w32",
                "PhoneOSNew": "2",
            }
            try:
                resp = requests.post(
                    domain,
                    data=payload,
                    headers=COMMON_HEADERS,
                    timeout=12,
                )
                data = resp.json()
            except Exception:
                break

            if not isinstance(data, dict):
                break
            rows = data.get("list") or []
            if not rows:
                break
            for raw in rows:
                if len(raw) >= 3:
                    all_rows.append([raw[0], raw[1], raw[2]])
            if len(rows) < page_size:
                break
            if len(all_rows) >= 800:
                break
        if all_rows:
            break
    return _normalize_df(all_rows)

# ==================== 2. 探测有效交易日（原代码逻辑） ====================
def probe_trade_date(date_str):
    df = fetch_strength(date_str)
    if df is None or df.empty:
        return "empty"
    return "ok"

@st.cache_data(ttl=3600, show_spinner=False)
def get_latest_trade_date(now_date_str=None):
    if now_date_str:
        cur = datetime.strptime(now_date_str, "%Y-%m-%d").date()
    else:
        cur = datetime.now().date()
    for _ in range(25):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            status = probe_trade_date(ds)
            if status == "ok":
                return ds
        cur -= timedelta(days=1)
    return (datetime.now().date() - timedelta(days=1)).strftime("%Y-%m-%d")

@st.cache_data(ttl=3600, show_spinner=False)
def get_prev_trade_date(base_date_str):
    cur = datetime.strptime(base_date_str, "%Y-%m-%d").date() - timedelta(days=1)
    for _ in range(25):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            status = probe_trade_date(ds)
            if status == "ok":
                return ds
        cur -= timedelta(days=1)
    return (datetime.strptime(base_date_str, "%Y-%m-%d").date() - timedelta(days=1)).strftime("%Y-%m-%d")

# ==================== 3. 获取5日区间强度（原代码核心：累加最近5个交易日） ====================
@st.cache_data(ttl=300, show_spinner=False)
def fetch_strength_range_avg(base_date_str, days=5):
    valid_days = []
    cur = datetime.strptime(base_date_str, "%Y-%m-%d").date()
    for _ in range(25):
        if len(valid_days) >= days:
            break
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            d_df = fetch_strength(ds)
            if d_df is not None and not d_df.empty:
                valid_days.append(ds)
        cur -= timedelta(days=1)

    if not valid_days:
        return pd.DataFrame(columns=["code", "name", "sum_strength"])

    name_map = {}
    sum_map = {}
    for d in valid_days:
        df_d = fetch_strength(d)
        for _, r in df_d.iterrows():
            c = r["code"]
            n = r["name"]
            s = r["strength"]
            name_map[c] = n
            sum_map[c] = sum_map.get(c, 0.0) + (s if not pd.isna(s) else 0.0)

    out = [{"code": c, "name": name_map[c], "sum_strength": v} for c, v in sum_map.items()]
    res = pd.DataFrame(out)
    if res.empty:
        return pd.DataFrame(columns=["code", "name", "sum_strength"])
    res = res.sort_values("sum_strength", ascending=False).reset_index(drop=True)
    res["rank_5d"] = res["sum_strength"].rank(ascending=False, method="min").astype(int)
    return res

# ==================== 页面与数据拉取 ====================
st.set_page_config(page_title="开盘啦概念板块强度筛选", layout="wide")
st.title("📊 开盘啦概念板块强度筛选（日内前10 + 5日区间前10）")

if "base_date" not in st.session_state:
    st.session_state.base_date = get_latest_trade_date()
if "prev_date" not in st.session_state:
    st.session_state.prev_date = get_prev_trade_date(st.session_state.base_date)

with st.sidebar:
    st.subheader("📅 交易日期设置")
    base_date = st.text_input("基准交易日（自动识别）", value=st.session_state.base_date)
    prev_date = st.text_input("上一交易日（自动识别）", value=st.session_state.prev_date)
    if st.button("🔄 重新拉取最新数据"):
        st.cache_data.clear()
        st.session_state.base_date = get_latest_trade_date()
        st.session_state.prev_date = get_prev_trade_date(st.session_state.base_date)
        st.rerun()
    st.caption("注：5日区间强度 = 最近5个交易日日内强度累加（原代码 fetch_strength_range_avg 逻辑）")

# ---------- 拉取今日、昨日、5日 ----------
with st.spinner("正在拉取今日强度、昨日强度与5日区间强度..."):
    df_today_all = fetch_strength(base_date)
    df_prev_all = fetch_strength(prev_date)
    df_5d_all = fetch_strength_range_avg(base_date, days=5)

if df_today_all.empty:
    st.error("未拉取到今日概念板块强度，请检查日期或稍后重试。")
    st.stop()

# 整理今日前10 + 带出昨日强度
df_today_top10 = df_today_all.sort_values("strength", ascending=False).head(10).reset_index(drop=True)
df_today_top10["rank_today"] = range(1, len(df_today_top10) + 1)

prev_map = dict(zip(df_prev_all["name"], df_prev_all["strength"])) if not df_prev_all.empty else {}
df_today_top10["prev_strength"] = df_today_top10["name"].map(prev_map)

# 整理5日区间强度前10（独立表）
df_5d_top10 = df_5d_all.head(10).reset_index(drop=True) if not df_5d_all.empty else pd.DataFrame(
    columns=["code", "name", "sum_strength", "rank_5d"]
)

# 保存初始数据到 session_state（支持用户编辑）
if "today_edit_key" not in st.session_state:
    st.session_state.today_edit_key = 0
if "5d_edit_key" not in st.session_state:
    st.session_state["5d_edit_key"] = 0

today_init = df_today_top10[["code", "name", "strength", "prev_strength"]].copy()
today_init.columns = ["代码", "板块名称", "今日日内强度", "昨日日内强度"]

five_init = df_5d_top10[["code", "name", "sum_strength"]].copy() if not df_5d_top10.empty else pd.DataFrame(columns=["code", "name", "sum_strength"])
five_init.columns = ["代码", "板块名称", "5日区间强度"]

# 用 key 记录拉取日期，换日期时重置编辑表
if st.session_state.get("loaded_date") != base_date:
    st.session_state["loaded_date"] = base_date
    st.session_state["today_df"] = today_init
    st.session_state["five_df"] = five_init

# ==================== 表1：今日日内强度前10（可编辑） ====================
st.subheader("① 表1：今日概念板块日内强度前10（可修改昨日强度/增删行）")
st.caption(f"基准日：{base_date} | 对比日：{prev_date} | 已自动带出昨日强度，可直接修改")

edited_today = st.data_editor(
    st.session_state["today_df"],
    num_rows="dynamic",
    use_container_width=True,
    key=f"editor_today_{base_date}",
    column_config={
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "今日日内强度": st.column_config.NumberColumn("今日日内强度", step=1),
        "昨日日内强度": st.column_config.NumberColumn("昨日日内强度（可改）", step=1),
    },
    hide_index=True,
)

# ==================== 表2：5日区间强度前10（独立表，可编辑） ====================
st.subheader("② 表2：5日概念板块区间强度前10（独立表，可修改/增删行）")
st.caption("该表由最近5个交易日日内强度累加得到（sum_strength），与日内前10不必一一对应")

edited_five = st.data_editor(
    st.session_state["five_df"],
    num_rows="dynamic",
    use_container_width=True,
    key=f"editor_5d_{base_date}",
    column_config={
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "5日区间强度": st.column_config.NumberColumn("5日区间强度", step=1),
    },
    hide_index=True,
)

# ==================== 清洗并计算 ====================
df_t = edited_today.copy()
df_t["板块名称"] = df_t["板块名称"].astype(str).str.strip()
df_t = df_t[df_t["板块名称"] != ""].copy()
df_t["今日日内强度"] = pd.to_numeric(df_t["今日日内强度"], errors="coerce")
df_t["昨日日内强度"] = pd.to_numeric(df_t["昨日日内强度"], errors="coerce")
df_t = df_t.dropna(subset=["今日日内强度"]).copy()
df_t["今日排名"] = df_t["今日日内强度"].rank(ascending=False, method="min").astype(int)
df_t["差值"] = df_t["今日日内强度"] - df_t["昨日日内强度"]

df_f = edited_five.copy()
df_f["板块名称"] = df_f["板块名称"].astype(str).str.strip()
df_f = df_f[df_f["板块名称"] != ""].copy()
df_f["5日区间强度"] = pd.to_numeric(df_f["5日区间强度"], errors="coerce")
df_f = df_f.dropna(subset=["5日区间强度"]).copy()
df_f["5日排名"] = df_f["5日区间强度"].rank(ascending=False, method="min").astype(int)

# 第10名5日区间强度门槛
threshold_5d_10 = df_f.sort_values("5日区间强度", ascending=False)["5日区间强度"].iloc[9] if len(df_f) >= 10 else np.nan

# 将表2的5日强度映射回表1；若表1板块不在表2中，用全量 df_5d_all 兜底查询其5日强度
map_5d_from_table = dict(zip(df_f["板块名称"], df_f["5日区间强度"]))
rank_5d_from_table = dict(zip(df_f["板块名称"], df_f["5日排名"]))
full_5d_map = dict(zip(df_5d_all["name"], df_5d_all["sum_strength"])) if not df_5d_all.empty else {}

df_t["5日区间强度"] = df_t["板块名称"].apply(
    lambda x: map_5d_from_table.get(x, full_5d_map.get(x, np.nan))
)
df_t["5日排名"] = df_t["板块名称"].apply(lambda x: rank_5d_from_table.get(x, np.nan))

# ==================== 条件判断 ====================
st.subheader("③ 筛选条件（按你的要求预置）")
c1, c2, c3, c4 = st.columns(4)
with c1:
    min_today = st.number_input("日内强度 >", value=1500, step=100)
with c2:
    min_5d = st.number_input("5日区间强度 >", value=5000, step=100)
with c3:
    min_diff = st.number_input("今日-昨日差值 >", value=550, step=50)
with c4:
    max_diff = st.number_input("今日-昨日差值 <", value=6500, step=100)

cond_rank = df_t["今日排名"] <= 10
cond_today = df_t["今日日内强度"] > min_today
cond_5d_val = df_t["5日区间强度"] > min_5d
if pd.notna(threshold_5d_10):
    cond_5d_gt10 = df_t["5日区间强度"] > threshold_5d_10
else:
    cond_5d_gt10 = df_t["5日区间强度"].notna()  # 不足10行时仅按>5000判断
cond_diff = (df_t["差值"] > min_diff) & (df_t["差值"] < max_diff)
cond_valid = df_t["昨日日内强度"].notna() & df_t["5日区间强度"].notna()

df_t["重点关注"] = cond_rank & cond_today & cond_5d_val & cond_5d_gt10 & cond_diff & cond_valid

# ==================== 输出与高亮 ====================
st.subheader("④ 计算结果（黄底加粗 = 全部条件满足）")
st.caption(f"当前表2第10名5日区间强度门槛 = {threshold_5d_10:.0f}" if pd.notna(threshold_5d_10) else "表2不足10行，暂未启用第10名门槛对比")

display_cols = ["今日排名", "代码", "板块名称", "今日日内强度", "昨日日内强度", "差值", "5日区间强度", "5日排名", "重点关注"]
out = df_t[display_cols].sort_values("今日日内强度", ascending=False).reset_index(drop=True)

def highlight_row(row):
    if bool(row["重点关注"]):
        return ["background-color: #FFF3CD; color: #B00020; font-weight: bold"] * len(row)
    return [""] * len(row)

styled = out.style.apply(highlight_row, axis=1).format({
    "今日日内强度": "{:.0f}",
    "昨日日内强度": "{:.0f}",
    "差值": "{:+.0f}",
    "5日区间强度": "{:.0f}",
    "5日排名": "{:.0f}",
}, na_rep="—")

st.dataframe(styled, use_container_width=True, hide_index=True)

focus = out[out["重点关注"]]
if not focus.empty:
    st.success(f"✅ 满足全部条件的概念板块共 {len(focus)} 个：")
    st.dataframe(focus, use_container_width=True, hide_index=True)
else:
    st.info("暂无同时满足全部条件的板块（可检查昨日强度或表2的5日区间强度是否已完整）。")

st.download_button(
    "⬇️ 下载筛选结果 CSV",
    out.to_csv(index=False).encode("utf-8-sig"),
    f"开盘啦板块强度筛选_{base_date}.csv",
    "text/csv",
)