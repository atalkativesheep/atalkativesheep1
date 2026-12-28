import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import datetime, timedelta, date

st.set_page_config(page_title="开盘啦概念板块强度筛选", layout="wide")

# ==================== 完全保留长截图中的接口配置 ====================
DOMAINS = [
    "https://apphis.longhuvip.com/w1/api/index.php",
    "https://apphwhq.longhuvip.com/w1/api/index.php",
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
    return "" if val is None else str(val).strip()

def _clean_name(val):
    return "" if val is None else str(val).strip()

def _normalize_df(rows):
    if not rows:
        return pd.DataFrame(columns=["code", "name", "strength"])
    df = pd.DataFrame(rows, columns=["code", "name", "strength"])
    df["code"] = df["code"].map(_clean_code)
    df["name"] = df["name"].map(_clean_name)
    df["strength"] = df["strength"].map(_to_float)
    return df[(df["name"] != "") & df["strength"].notna()].copy()

# ==================== 1. 拉取单日概念板块强度（长截图原逻辑） ====================
@st.cache_data(ttl=300, show_spinner=False)
def fetch_strength(date_str, page_size=30, max_pages=35):
    if not date_str:
        return pd.DataFrame(columns=["code", "name", "strength"])

    all_rows = []
    for domain in DOMAINS:
        all_rows = []
        url_failed = False
        page = 0
        while page < max_pages:
            payload = {
                "a": "RealRankingInfo",
                "c": "ZhiShuRanking",
                "Date": date_str,
                "Type": "1",
                "Order": "1",
                "ZSType": "2",
                "Index": str(page * page_size),
                "st": str(page_size),
                "apiv": "w32",
                "PhoneOSNew": "2",
            }
            try:
                resp = requests.post(domain, data=payload, headers=COMMON_HEADERS, timeout=12)
                if resp.status_code != 200:
                    url_failed = True
                    break
                data = resp.json()
            except Exception:
                url_failed = True
                break

            rows = data.get("list") or []
            if not rows:
                break

            for row in rows:
                if isinstance(row, (list, tuple)) and len(row) >= 2:
                    code = row[0]
                    name = row[1]
                    strength = row[2] if len(row) > 2 else None
                    all_rows.append([code, name, strength])

            if len(rows) < page_size:
                break
            page += 1
            if len(all_rows) >= 800:
                break

        if all_rows and not url_failed:
            break

    return _normalize_df(all_rows)

# ==================== 2. 有效交易日探测（恢复长截图完整探测） ====================
def probe_trade_date(date_str):
    df = fetch_strength(date_str)
    if df is not None and not df.empty:
        return "valid"
    return "empty"

@st.cache_data(ttl=3600, show_spinner=False)
def get_latest_trade_date():
    cur = (datetime.utcnow() + timedelta(hours=8)).date()
    for _ in range(25):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            if probe_trade_date(ds) == "valid":
                return ds
        cur -= timedelta(days=1)
    return (datetime.utcnow() + timedelta(hours=8)).date().strftime("%Y-%m-%d")

@st.cache_data(ttl=3600, show_spinner=False)
def get_prev_trade_date(base_date_str):
    cur = datetime.strptime(base_date_str, "%Y-%m-%d").date() - timedelta(days=1)
    for _ in range(25):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            if probe_trade_date(ds) == "valid":
                return ds
        cur -= timedelta(days=1)
    return cur.strftime("%Y-%m-%d")

# ==================== 3. 5日区间强度（长截图 fetch_strength_range_avg 原逻辑） ====================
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
            code = r["code"] or r["name"]
            name_map[code] = r["name"]
            sum_map[code] = sum_map.get(code, 0.0) + float(r["strength"])

    out = [{"code": c, "name": name_map[c], "sum_strength": v} for c, v in sum_map.items()]
    res = pd.DataFrame(out, columns=["code", "name", "sum_strength"])
    if res.empty:
        return pd.DataFrame(columns=["code", "name", "sum_strength"])
    return res.sort_values("sum_strength", ascending=False).reset_index(drop=True)

# ==================== 页面与自动拉取 ====================
st.title("📊 开盘啦概念板块强度筛选（日内前10 + 5日区间前10）")

if "base_date" not in st.session_state:
    st.session_state.base_date = get_latest_trade_date()
if "prev_date" not in st.session_state:
    st.session_state.prev_date = get_prev_trade_date(st.session_state.base_date)

with st.sidebar:
    st.subheader("📅 日期设置")
    base_date = st.text_input("基准交易日", value=st.session_state.base_date)
    prev_date = st.text_input("上一交易日", value=st.session_state.prev_date)

    if st.button("🔄 重新拉取", use_container_width=True):
        st.cache_data.clear()
        st.session_state.base_date = get_latest_trade_date()
        st.session_state.prev_date = get_prev_trade_date(st.session_state.base_date)
        st.session_state.pop("loaded_key", None)
        st.rerun()

with st.spinner("正在拉取今日日内强度前10、昨日强度与5日区间强度前10..."):
    df_today_all = fetch_strength(base_date)
    df_prev_all = fetch_strength(prev_date)
    df_5d_all = fetch_strength_range_avg(base_date, days=5)

if df_today_all.empty:
    st.error(f"基准日 {base_date} 未拉到数据，请确认日期或点击左侧重新拉取。")
    st.stop()

# 表1初始数据：今日前10 + 对应昨日强度
today_top10 = df_today_all.sort_values("strength", ascending=False).head(10).reset_index(drop=True)
prev_map = dict(zip(df_prev_all["name"], df_prev_all["strength"])) if not df_prev_all.empty else {}

today_init = pd.DataFrame({
    "代码": today_top10["code"],
    "板块名称": today_top10["name"],
    "今日日内强度": today_top10["strength"],
    "昨日日内强度": today_top10["name"].map(prev_map),
})

# 表2初始数据：5日区间强度前10（独立表）
five_top10 = df_5d_all.sort_values("sum_strength", ascending=False).head(10).reset_index(drop=True) if not df_5d_all.empty else pd.DataFrame(columns=["code", "name", "sum_strength"])
five_init = pd.DataFrame({
    "代码": five_top10["code"] if not five_top10.empty else [],
    "板块名称": five_top10["name"] if not five_top10.empty else [],
    "5日区间强度": five_top10["sum_strength"] if not five_top10.empty else [],
})

load_key = f"{base_date}|{prev_date}"
if st.session_state.get("loaded_key") != load_key:
    st.session_state["loaded_key"] = load_key
    st.session_state["today_df"] = today_init
    st.session_state["five_df"] = five_init

# ==================== 表1：今日日内强度前10 ====================
st.subheader("① 表1：今日概念板块日内强度前10（可修改昨日强度/增删行）")
st.caption(f"基准日：{base_date} | 上一交易日：{prev_date}（已自动带出昨日强度，可直接改）")

edited_today = st.data_editor(
    st.session_state["today_df"],
    num_rows="dynamic",
    use_container_width=True,
    key="editor_today",
    column_config={
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "今日日内强度": st.column_config.NumberColumn("今日日内强度", step=1),
        "昨日日内强度": st.column_config.NumberColumn("昨日日内强度", step=1),
    },
    hide_index=True,
)

# ==================== 表2：5日区间强度前10 ====================
st.subheader("② 表2：5日概念板块区间强度前10（独立表，可增删改）")
st.caption("由最近5个有效交易日日内强度累加得到（sum_strength），与表1板块不必一一对应")

edited_five = st.data_editor(
    st.session_state["five_df"],
    num_rows="dynamic",
    use_container_width=True,
    key="editor_five",
    column_config={
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "5日区间强度": st.column_config.NumberColumn("5日区间强度", step=1),
    },
    hide_index=True,
)

# ==================== 清洗、合并与计算 ====================
df_t = edited_today.copy()
df_t["板块名称"] = df_t["板块名称"].astype(str).str.strip()
df_t = df_t[(df_t["板块名称"] != "") & (df_t["板块名称"] != "None")].copy()
df_t["今日日内强度"] = pd.to_numeric(df_t["今日日内强度"], errors="coerce")
df_t["昨日日内强度"] = pd.to_numeric(df_t["昨日日内强度"], errors="coerce")
df_t = df_t.dropna(subset=["今日日内强度"]).copy()

df_t["今日排名"] = df_t["今日日内强度"].rank(ascending=False, method="min").astype(int)
df_t["差值"] = df_t["今日日内强度"] - df_t["昨日日内强度"]

df_f = edited_five.copy()
df_f["板块名称"] = df_f["板块名称"].astype(str).str.strip()
df_f = df_f[(df_f["板块名称"] != "") & (df_f["板块名称"] != "None")].copy()
df_f["5日区间强度"] = pd.to_numeric(df_f["5日区间强度"], errors="coerce")
df_f = df_f.dropna(subset=["5日区间强度"]).sort_values("5日区间强度", ascending=False).reset_index(drop=True)

if not df_f.empty:
    df_f["5日排名"] = df_f["5日区间强度"].rank(ascending=False, method="min").astype(int)
    threshold_5d_10 = df_f["5日区间强度"].iloc[9] if len(df_f) >= 10 else np.nan
else:
    df_f["5日排名"] = pd.Series(dtype=float)
    threshold_5d_10 = np.nan

# 5日数据映射到表1：表2优先，未命中则用全量5日结果兜底
map_5d_table = dict(zip(df_f["板块名称"], df_f["5日区间强度"])) if not df_f.empty else {}
rank_5d_table = dict(zip(df_f["板块名称"], df_f["5日排名"])) if not df_f.empty else {}
map_5d_full = dict(zip(df_5d_all["name"], df_5d_all["sum_strength"])) if not df_5d_all.empty else {}
df_t["5日区间强度"] = df_t["板块名称"].apply(lambda x: map_5d_table.get(x, map_5d_full.get(x, np.nan)))
df_t["5日排名"] = df_t["板块名称"].apply(lambda x: rank_5d_table.get(x, np.nan))

# ==================== 筛选门槛与重点标注 ====================
st.subheader("③ 筛选与着重标注")

c1, c2, c3, c4 = st.columns(4)
with c1:
    min_today = st.number_input("日内强度 >", value=1500, step=100)
with c2:
    min_5d = st.number_input("5日区间强度 >", value=5000, step=100)
with c3:
    min_diff = st.number_input("差值 >", value=550, step=50)
with c4:
    max_diff = st.number_input("差值 <", value=6500, step=100)

# 条件1：日内排名前10 且 今日>1500
cond_rank = df_t["今日排名"] <= 10
cond_today = df_t["今日日内强度"] > min_today

# 条件2：5日区间强度>5000 且 大于前10（在5日前10内 / 大于第10名门槛）
cond_5d_val = df_t["5日区间强度"] > min_5d
if pd.notna(threshold_5d_10):
    cond_5d_top10 = (df_t["5日排名"] <= 10) | (df_t["5日区间强度"] > threshold_5d_10)
else:
    cond_5d_top10 = df_t["5日排名"] <= 10
cond_5d = cond_5d_val & cond_5d_top10 & df_t["5日区间强度"].notna()

# 条件3：差值 > 550 且 < 6500
cond_diff = (df_t["差值"] > min_diff) & (df_t["差值"] < max_diff)
cond_has_prev = df_t["昨日日内强度"].notna()

df_t["重点关注"] = cond_rank & cond_today & cond_5d & cond_diff & cond_has_prev

# ==================== 表3：结果输出与高亮 ====================
st.subheader("④ 结果表（黄底红字加粗 = 同时满足全部条件）")
if pd.notna(threshold_5d_10):
    st.caption(f"表2第10名5日区间强度门槛：{threshold_5d_10:.0f}")
else:
    st.caption("表2不足10行，5日“大于前10”暂按 5日排名<=10 判断。")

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
    st.success(f"✅ 满足全部条件的板块共 {len(focus)} 个：")
    st.dataframe(focus, use_container_width=True, hide_index=True)
else:
    st.info("暂无满足全部条件的板块（可修改表1昨日强度或表2的5日区间强度后自动刷新）。")

st.download_button(
    "⬇️ 下载结果CSV",
    out.to_csv(index=False).encode("utf-8-sig"),
    f"开盘啦强度筛选_{base_date}.csv",
    "text/csv",
)