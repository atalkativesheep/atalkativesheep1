import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import datetime, timedelta

st.set_page_config(page_title="开盘啦强度双表独立筛选", layout="wide")
st.title("📊 开盘啦概念板块强度筛选（日内前10 + 5日区间前10 独立版）")

# ==================== 接口配置 ====================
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
        s = str(val).strip()
        if s == "" or s.lower() in ("none", "nan", "null", "--"):
            return np.nan
        return float(s)
    except Exception:
        return np.nan

def _clean(val):
    return "" if val is None else str(val).strip()

def _extract_list(data):
    if not isinstance(data, dict):
        return []
    for k in ("list", "List", "data", "Data", "result", "Result"):
        v = data.get(k)
        if isinstance(v, list) and len(v) > 0:
            return v
    return []

def _pad_df(df, cols, n=10):
    if df is None or df.empty:
        return pd.DataFrame([{c: ("" if c in ("代码", "板块名称") else np.nan) for c in cols} for _ in range(n)])
    df = df.reset_index(drop=True)
    if len(df) < n:
        extra = pd.DataFrame([{c: ("" if c in ("代码", "板块名称") else np.nan) for c in cols} for _ in range(n - len(df))])
        df = pd.concat([df, extra], ignore_index=True)
    return df.head(n)

# ==================== 接口A：单日日内强度（ZSType=7） ====================
@st.cache_data(ttl=300, show_spinner=False)
def fetch_intraday_strength(date_str, page_size=30, max_pages=35):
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
            rows = _extract_list(data)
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
    df = df[(df["name"] != "") & df["strength"].notna()].drop_duplicates(subset=["name"])
    return df.sort_values("strength", ascending=False).reset_index(drop=True)

# ==================== 交易日探测 ====================
def probe_valid_date(date_str):
    df = fetch_intraday_strength(date_str, page_size=5, max_pages=1)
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
    """回溯n_days个有效交易日，确保5日区间强度口径准确"""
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
    return (datetime.strptime(end_str, "%Y-%m-%d").date() - timedelta(days=n_days + 3)).strftime("%Y-%m-%d")

# ==================== 接口B：5日区间强度（多策略容错） ====================
def _parse_5d_row(r):
    if isinstance(r, dict):
        code = r.get("code") or r.get("Code") or r.get("stock_id") or r.get("ID") or ""
        name = r.get("name") or r.get("Name") or r.get("plate_name") or r.get("title") or ""
        for k in ("range_strength", "Strength", "strength", "zst", "ZhiShuStrength", "val", "value"):
            if k in r:
                raw = r[k]
                s = str(raw)
                if any(u in s for u in ("亿", "万", "%", "元")):
                    continue
                val = _to_float(raw)
                if not np.isnan(val):
                    return _clean(code), _clean(name), val
        return "", "", np.nan

    if isinstance(r, (list, tuple)) and len(r) >= 3:
        code = _clean(r[0])
        name = _clean(r[1])
        # 优先兼容原代码 r[11]，其次尝试常见强度列 r[2] 及其他纯数字列
        idx_order = []
        if len(r) > 11:
            idx_order.append(11)
        idx_order.append(2)
        idx_order.extend([i for i in range(3, min(len(r), 15)) if i != 11])

        for idx in idx_order:
            if idx >= len(r):
                continue
            raw = r[idx]
            if raw is None:
                continue
            s = str(raw).strip()
            if any(u in s for u in ("亿", "万", "%", "元")):
                continue
            val = _to_float(raw)
            if not np.isnan(val):
                return code, name, val
    return "", "", np.nan

@st.cache_data(ttl=300, show_spinner=False)
def fetch_5d_range_strength(base_date_str, days=5):
    d_end = base_date_str
    d_start = get_5d_start_date(base_date_str, days)

    # 多接口变体：兼容 GetInterviewsByDatePlate / RealRankingInfo 区间模式
    base_variants = [
        {
            "a": "GetInterviewsByDatePlate", "c": "ZhiShuRanking",
            "DStart": d_start, "DEnd": d_end,
            "Type": "1", "ZSType": "7", "Order": "1",
            "apiv": "w32", "PhoneOSNew": "2",
        },
        {
            "a": "RealRankingInfo", "c": "ZhiShuRanking",
            "DStart": d_start, "DEnd": d_end,
            "Type": "1", "ZSType": "7", "Order": "1",
            "apiv": "w32", "PhoneOSNew": "2",
        },
        {
            "a": "GetInterviewsByDatePlate", "c": "ZhiShuRanking",
            "DStart": d_start, "DEnd": d_end,
            "Type": "1", "Order": "1",
            "apiv": "w32", "PhoneOSNew": "2",
        },
        {
            "a": "GetInterviewsByDatePlate", "c": "ZhiShuRanking",
            "DStart": d_start.replace("-", ""), "DEnd": d_end.replace("-", ""),
            "Type": "1", "ZSType": "7", "Order": "1",
            "apiv": "w44", "PhoneOSNew": "2",
        },
    ]

    page_size = 50
    max_pages = 10

    for variant in base_variants:
        for domain in DOMAINS:
            all_rows = []
            url_failed = False
            page = 0
            while page < max_pages:
                payload = dict(variant)
                payload["Index"] = str(page * page_size)
                payload["st"] = str(page_size)
                try:
                    resp = requests.post(domain, data=payload, headers=COMMON_HEADERS, timeout=12)
                    if resp.status_code != 200:
                        url_failed = True
                        break
                    data = resp.json()
                except Exception:
                    url_failed = True
                    break

                rows = _extract_list(data)
                if not rows:
                    break

                for r in rows:
                    code, name, strength = _parse_5d_row(r)
                    if name and not np.isnan(strength):
                        all_rows.append([code, name, strength])

                if len(rows) < page_size or len(all_rows) >= 500:
                    break
                page += 1

            if all_rows and not url_failed:
                df = pd.DataFrame(all_rows, columns=["code", "name", "range_strength"])
                df = df[df["name"] != ""].drop_duplicates(subset=["name"])
                if not df.empty:
                    return df.sort_values("range_strength", ascending=False).reset_index(drop=True)

    return pd.DataFrame(columns=["code", "name", "range_strength"])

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
    if api_today_ok else pd.DataFrame(columns=["code", "name", "strength"])
)
prev_map = dict(zip(df_prev_all["name"], df_prev_all["strength"])) if not df_prev_all.empty else {}

today_raw = pd.DataFrame({
    "代码": today_top10["code"] if not today_top10.empty else pd.Series(dtype=str),
    "板块名称": today_top10["name"] if not today_top10.empty else pd.Series(dtype=str),
    "今日日内强度": today_top10["strength"] if not today_top10.empty else pd.Series(dtype=float),
    "昨日日内强度": today_top10["name"].map(prev_map) if not today_top10.empty else pd.Series(dtype=float),
})
today_init = _pad_df(today_raw, ["代码", "板块名称", "今日日内强度", "昨日日内强度"], n=10)

# ==================== 表2：5日区间强度前10（独立表） ====================
five_top10 = (
    df_5d_all.sort_values("range_strength", ascending=False).head(10).reset_index(drop=True)
    if api_5d_ok else pd.DataFrame(columns=["code", "name", "range_strength"])
)
five_raw = pd.DataFrame({
    "代码": five_top10["code"] if not five_top10.empty else pd.Series(dtype=str),
    "板块名称": five_top10["name"] if not five_top10.empty else pd.Series(dtype=str),
    "5日区间强度": five_top10["range_strength"] if not five_top10.empty else pd.Series(dtype=float),
})
five_init = _pad_df(five_raw, ["代码", "板块名称", "5日区间强度"], n=10)

load_key = f"{base_date}|{prev_date}"
if st.session_state.get("loaded_key") != load_key:
    st.session_state["loaded_key"] = load_key
    st.session_state["today_df"] = today_init
    st.session_state["five_df"] = five_init

if not api_today_ok:
    st.warning("今日日内强度接口未返回数据，可在表1直接填/改数值；5日区间表同样支持手动补录。")
if not api_5d_ok:
    st.warning("5日区间强度接口未返回数据（可能接口临时变动或当日无区间数据），可在表2直接填入开盘啦APP多日统计中的5日区间强度。")

# ==================== 渲染表1 ====================
st.subheader("① 表1：今日概念板块日内强度前10（可修改昨日强度/增删行）")
edited_today = st.data_editor(
    st.session_state["today_df"],
    num_rows="dynamic", use_container_width=True,
    key=f"ed_today_{load_key}",
    column_config={
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "今日日内强度": st.column_config.NumberColumn("今日日内强度", step=1),
        "昨日日内强度": st.column_config.NumberColumn("昨日日内强度", step=1),
    },
    hide_index=True,
)

# ==================== 渲染表2 ====================
st.subheader("② 表2：5日概念板块区间强度前10（独立表，可增删改）")
st.caption("与表1独立，不必一一对应。数值来源：开盘啦多日统计→5日区间强度。")
edited_five = st.data_editor(
    st.session_state["five_df"],
    num_rows="dynamic", use_container_width=True,
    key=f"ed_five_{load_key}",
    column_config={
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "5日区间强度": st.column_config.NumberColumn("5日区间强度", step=1),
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
cond_5d_gt = (df_t["5日区间强度"] > threshold_5d_10) if pd.notna(threshold_5d_10) else (df_t["5日排名"] <= 10)
cond_has = df_t["昨日日内强度"].notna() & df_t["5日区间强度"].notna()

df_t["重点关注"] = cond_rank & cond_today & cond_diff & cond_5d_val & cond_5d_gt & cond_has

st.subheader("④ 结果表（黄底红字加粗 = 全部条件满足）")
if pd.notna(threshold_5d_10):
    st.caption(f"表2第10名5日区间强度门槛：{threshold_5d_10:.0f}")
else:
    st.caption("表2不足10行，5日“大于前10”按5日排名<=10判断。")

display_cols = ["今日排名", "板块名称", "今日日内强度", "昨日日内强度", "差值", "5日区间强度", "5日排名", "重点关注"]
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