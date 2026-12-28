import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import datetime, timedelta

st.set_page_config(page_title="开盘啦强度双表独立筛选", layout="wide")
st.title("📊 开盘啦概念板块强度筛选（日内前10 + 5日区间前10 独立版）")

# ==================== 接口配置 ====================
# 单日日内强度接口域名
DOMAINS = [
    "https://apphwhq.longhuvip.com/w1/api/index.php",
    "https://apphis.longhuvip.com/w1/api/index.php",
    "https://apphq.longhuvip.com/w1/api/index.php",
    "https://apphwshhq.longhuvip.com/w1/api/index.php",
]

# 区间强度接口域名
INTERVAL_DOMAINS = [
    "https://apphwshhq.longhuvip.com/w1/api/index.php",
    "https://apphwhq.longhuvip.com/w1/api/index.php",
    "https://apphq.longhuvip.com/w1/api/index.php",
    "https://apphis.longhuvip.com/w1/api/index.php",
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
        s = str(val).strip().replace(",", "")
        if s == "" or s.lower() in ("none", "nan", "null", "--"):
            return np.nan
        return float(s)
    except Exception:
        return np.nan

def _clean(val):
    return "" if val is None else str(val).strip()

def _extract_rows(data):
    if not isinstance(data, dict):
        return []
    for k in ("list", "List", "data", "Data", "result", "Result"):
        v = data.get(k)
        if isinstance(v, list) and len(v) > 0:
            return v
    return []

def _pad_df(df, cols, n=10):
    if df is None or df.empty:
        return pd.DataFrame([
            {c: ("" if c in ("代码", "板块名称") else np.nan) for c in cols}
            for _ in range(n)
        ])
    df = df.reset_index(drop=True)
    if len(df) < n:
        extra = pd.DataFrame([
            {c: ("" if c in ("代码", "板块名称") else np.nan) for c in cols}
            for _ in range(n - len(df))
        ])
        df = pd.concat([df, extra], ignore_index=True)
    return df.head(n)

# ==================== 接口A：单日日内强度（ZSType=7） ====================
# 说明：apphwhq 只保留最近几个交易日的数据；更早日期会自动走 apphis（每页20条可正常分页）
@st.cache_data(ttl=300, show_spinner=False)
def fetch_intraday_strength(date_str, page_size=20, max_pages=20):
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
                "ZSType": "7",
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

            rows = _extract_rows(data)
            if not rows:
                break

            for r in rows:
                if isinstance(r, (list, tuple)) and len(r) >= 3:
                    all_rows.append([_clean(r[0]), _clean(r[1]), _to_float(r[2])])

            if len(rows) < page_size or len(all_rows) >= 800:
                break
            page += 1

        if all_rows and not url_failed:
            break

    if not all_rows:
        return pd.DataFrame(columns=["code", "name", "strength"])

    df = pd.DataFrame(all_rows, columns=["code", "name", "strength"])
    df = df[(df["name"] != "") & df["strength"].notna()]
    df = df.drop_duplicates(subset=["name"])
    return df.sort_values("strength", ascending=False).reset_index(drop=True)

# ==================== 交易日探测 ====================
def probe_valid_date(date_str):
    df = fetch_intraday_strength(date_str, page_size=20, max_pages=1)
    return not df.empty

def get_latest_date():
    cur = (datetime.utcnow() + timedelta(hours=8)).date()
    for _ in range(15):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            if probe_valid_date(ds):
                return ds
        cur -= timedelta(days=1)
    return (datetime.utcnow() + timedelta(hours=8)).date().strftime("%Y-%m-%d")

def get_prev_date(base_str):
    cur = datetime.strptime(base_str, "%Y-%m-%d").date() - timedelta(days=1)
    for _ in range(15):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            if probe_valid_date(ds):
                return ds
        cur -= timedelta(days=1)
    return cur.strftime("%Y-%m-%d")

def get_5d_start_date(end_str, n_days=5):
    """从 end_str 回溯 n_days 个有效交易日（含 end_str 当天）"""
    cur = datetime.strptime(end_str, "%Y-%m-%d").date()
    count = 0
    for _ in range(30):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            if probe_valid_date(ds):
                count += 1
                if count == n_days:
                    return ds
        cur -= timedelta(days=1)
    # 极端情况兜底
    return (
        datetime.strptime(end_str, "%Y-%m-%d").date()
        - timedelta(days=n_days + 3)
    ).strftime("%Y-%m-%d")

# ==================== 接口B：5日区间强度（正确接口） ====================
@st.cache_data(ttl=300, show_spinner=False)
def fetch_5d_range_strength(base_date_str, days=5):
    """
    正确接口：
      a=GetInterviewsByDateZS
      c=StockLineData
      Type=9
      DStart=区间起始交易日
      DEnd=区间结束交易日
    返回：List 子数组索引 [11] 为区间强度
    """
    d_end = base_date_str
    d_start = get_5d_start_date(base_date_str, days)

    page_size = 20
    max_pages = 20

    for domain in INTERVAL_DOMAINS:
        all_rows = []
        url_failed = False
        page = 0

        while page < max_pages:
            payload = {
                "a": "GetInterviewsByDateZS",
                "c": "StockLineData",
                "DStart": d_start,
                "DEnd": d_end,
                "Type": "9",
                "Order": "1",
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

            rows = _extract_rows(data)
            if not rows:
                break

            for r in rows:
                # 正确字段：r[0]=代码，r[1]=板块名称，r[11]=区间强度
                if isinstance(r, (list, tuple)) and len(r) >= 12:
                    code = _clean(r[0])
                    name = _clean(r[1])
                    strength = _to_float(r[11])
                    if name and not np.isnan(strength):
                        all_rows.append([code, name, strength])

            if len(rows) < page_size or len(all_rows) >= 800:
                break
            page += 1

        if all_rows and not url_failed:
            break

    if not all_rows:
        return pd.DataFrame(columns=["code", "name", "range_strength"])

    df = pd.DataFrame(all_rows, columns=["code", "name", "range_strength"])
    df = df[df["name"] != ""].drop_duplicates(subset=["name"])
    return df.sort_values("range_strength", ascending=False).reset_index(drop=True)

# ==================== 页面与拉取 ====================
if "base_date" not in st.session_state:
    st.session_state.base_date = get_latest_date()
if "prev_date" not in st.session_state:
    st.session_state.prev_date = get_prev_date(st.session_state.base_date)

with st.sidebar:
    st.subheader("📅 日期")
    base_date = st.text_input("基准交易日", value=st.session_state.base_date)
    prev_date = st.text_input("上一交易日", value=st.session_state.prev_date)

    if st.button("🔄 重新拉取", use_container_width=True):
        st.cache_data.clear()
        st.session_state.base_date = get_latest_date()
        st.session_state.prev_date = get_prev_date(st.session_state.base_date)
        st.session_state.pop("loaded_key", None)
        st.rerun()

with st.spinner("正在独立拉取【今日日内强度】与【5日区间强度】..."):
    df_today_all = fetch_intraday_strength(base_date)
    df_prev_all = fetch_intraday_strength(prev_date)
    df_5d_all = fetch_5d_range_strength(base_date, days=5)

api_today_ok = not df_today_all.empty
api_5d_ok = not df_5d_all.empty

st.sidebar.caption(
    f"今日日内样本：{len(df_today_all)} 条\n\n"
    f"昨日日内样本：{len(df_prev_all)} 条\n\n"
    f"5日区间样本：{len(df_5d_all)} 条"
)

# ==================== 表1：今日日内强度前10 ====================
today_top10 = (
    df_today_all.sort_values("strength", ascending=False).head(10).reset_index(drop=True)
    if api_today_ok else
    pd.DataFrame(columns=["code", "name", "strength"])
)
prev_map = (
    dict(zip(df_prev_all["name"], df_prev_all["strength"]))
    if not df_prev_all.empty else {}
)

if api_today_ok and not today_top10.empty:
    today_raw = pd.DataFrame({
        "代码": today_top10["code"],
        "板块名称": today_top10["name"],
        "今日日内强度": today_top10["strength"],
        "昨日日内强度": today_top10["name"].map(prev_map),
    })
else:
    today_raw = pd.DataFrame(columns=["代码", "板块名称", "今日日内强度", "昨日日内强度"])

today_init = _pad_df(today_raw, ["代码", "板块名称", "今日日内强度", "昨日日内强度"], n=10)

# ==================== 表2：5日区间强度前10 ====================
five_top10 = (
    df_5d_all.sort_values("range_strength", ascending=False).head(10).reset_index(drop=True)
    if api_5d_ok else
    pd.DataFrame(columns=["code", "name", "range_strength"])
)

if api_5d_ok and not five_top10.empty:
    five_raw = pd.DataFrame({
        "代码": five_top10["code"],
        "板块名称": five_top10["name"],
        "5日区间强度": five_top10["range_strength"],
    })
else:
    five_raw = pd.DataFrame(columns=["代码", "板块名称", "5日区间强度"])

five_init = _pad_df(five_raw, ["代码", "板块名称", "5日区间强度"], n=10)

load_key = f"{base_date}|{prev_date}"
if st.session_state.get("loaded_key") != load_key:
    st.session_state["loaded_key"] = load_key
    st.session_state["today_df"] = today_init
    st.session_state["five_df"] = five_init

if not api_today_ok:
    st.warning("今日日内强度接口未返回数据，可在表1直接填/改数值；5日区间表同样支持手动补录。")
if not api_5d_ok:
    st.warning("5日区间强度接口未返回数据，可在表2直接填入开盘啦APP多日统计中的5日区间强度。")

# ==================== 渲染表1 ====================
st.subheader("① 表1：今日概念板块日内强度前10（可修改昨日强度/增删行）")
edited_today = st.data_editor(
    st.session_state["today_df"],
    num_rows="dynamic",
    use_container_width=True,
    key=f"ed_today_{load_key}",
    column_config={
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "今日日内强度": st.column_config.NumberColumn("今日日内强度", step=1, format="%.0f"),
        "昨日日内强度": st.column_config.NumberColumn("昨日日内强度", step=1, format="%.0f"),
    },
    hide_index=True,
)

# ==================== 渲染表2 ====================
st.subheader("② 表2：5日概念板块区间强度前10（独立表，可增删改）")
st.caption("与表1独立，不必一一对应。数值来源：开盘啦多日统计→5日区间强度。")
edited_five = st.data_editor(
    st.session_state["five_df"],
    num_rows="dynamic",
    use_container_width=True,
    key=f"ed_five_{load_key}",
    column_config={
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "5日区间强度": st.column_config.NumberColumn("5日区间强度", step=1, format="%.0f"),
    },
    hide_index=True,
)

# ==================== 清洗与合并计算 ====================
df_t = edited_today.copy()
df_t["板块名称"] = df_t["板块名称"].astype(str).str.strip()
df_t = df_t[(df_t["板块名称"] != "") & (df_t["板块名称"] != "None")].copy()
df_t["今日日内强度"] = pd.to_numeric(df_t["今日日内强度"], errors="coerce")
df_t["昨日日内强度"] = pd.to_numeric(df_t["昨日日内强度"], errors="coerce")
df_t = df_t.dropna(subset=["今日日内强度"]).copy()

df_f = edited_five.copy()
df_f["板块名称"] = df_f["板块名称"].astype(str).str.strip()
df_f = df_f[(df_f["板块名称"] != "") & (df_f["板块名称"] != "None")].copy()
df_f["5日区间强度"] = pd.to_numeric(df_f["5日区间强度"], errors="coerce")
df_f = df_f.dropna(subset=["5日区间强度"]).sort_values("5日区间强度", ascending=False).reset_index(drop=True)

if df_t.empty:
    st.info("请在表1填入至少一行有效日内强度数据。")
    st.stop()

df_t["今日排名"] = df_t["今日日内强度"].rank(ascending=False, method="min").astype(int)
df_t["差值"] = df_t["今日日内强度"] - df_t["昨日日内强度"]

if not df_f.empty:
    df_f["5日排名"] = df_f["5日区间强度"].rank(ascending=False, method="min").astype(int)
    threshold_5d_10 = df_f["5日区间强度"].iloc[9] if len(df_f) >= 10 else np.nan
else:
    df_f["5日排名"] = pd.Series(dtype=float)
    threshold_5d_10 = np.nan

map_5d = dict(zip(df_f["板块名称"], df_f["5日区间强度"])) if not df_f.empty else {}
rank_5d = dict(zip(df_f["板块名称"], df_f["5日排名"])) if not df_f.empty else {}

df_t["5日区间强度"] = df_t["板块名称"].map(map_5d)
df_t["5日排名"] = df_t["板块名称"].map(rank_5d)

# ==================== 筛选门槛与标注 ====================
st.subheader("③ 筛选门槛与重点标注")
c1, c2, c3, c4 = st.columns(4)
with c1:
    min_today = st.number_input("日内强度 >", value=1500, step=100)
with c2:
    min_5d = st.number_input("5日区间强度 >", value=5000, step=100)
with c3:
    min_diff = st.number_input("差值 >", value=550, step=50)
with c4:
    max_diff = st.number_input("差值 <", value=6500, step=100)

cond_rank = df_t["今日排名"] <= 10
cond_today = df_t["今日日内强度"] > min_today
cond_diff = (df_t["差值"] > min_diff) & (df_t["差值"] < max_diff)
cond_5d_val = df_t["5日区间强度"] > min_5d

if pd.notna(threshold_5d_10):
    cond_5d_gt = df_t["5日区间强度"] > threshold_5d_10
else:
    cond_5d_gt = df_t["5日排名"] <= 10

cond_has = df_t["昨日日内强度"].notna() & df_t["5日区间强度"].notna()
df_t["重点关注"] = (
    cond_rank & cond_today & cond_diff & cond_5d_val & cond_5d_gt & cond_has
)

st.subheader("④ 结果表（黄底红字加粗 = 全部条件满足）")
if pd.notna(threshold_5d_10):
    st.caption(f"表2第10名5日区间强度门槛：{threshold_5d_10:.0f}")
else:
    st.caption("表2不足10行，5日“大于前10”按5日排名<=10判断。")

display_cols = [
    "今日排名", "板块名称", "今日日内强度", "昨日日内强度",
    "差值", "5日区间强度", "5日排名", "重点关注"
]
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
    st.success(f"✅ 满足全部条件：{len(focus)} 个板块")
    st.dataframe(focus, use_container_width=True, hide_index=True)
else:
    st.info("暂无同时满足全部条件的板块（确保表1昨日强度、表2对应5日区间强度已填全，且差值在550~6500之间）。")

st.download_button(
    "⬇️ 下载结果CSV",
    out.to_csv(index=False).encode("utf-8-sig"),
    f"开盘啦筛选_{base_date}.csv",
    "text/csv",
)