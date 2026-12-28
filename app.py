import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import datetime, timedelta

st.set_page_config(page_title="开盘啦概念强度筛选（表格模式）", layout="wide")

# ==================== 开盘啦接口（保留原代码口径） ====================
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

def _to_float(v):
    try:
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return np.nan
        return float(v)
    except Exception:
        return np.nan

def _norm_df(rows):
    if not rows:
        return pd.DataFrame(columns=["code", "name", "strength"])
    df = pd.DataFrame(rows, columns=["code", "name", "strength"])
    df["code"] = df["code"].astype(str).str.strip()
    df["name"] = df["name"].astype(str).str.strip()
    df["strength"] = df["strength"].map(_to_float)
    return df[(df["name"] != "") & df["strength"].notna()].copy()

@st.cache_data(ttl=300, show_spinner=False)
def fetch_strength(date_str, page_size=30, max_pages=35, quick=False):
    if quick:
        page_size, max_pages = 5, 1
    timeout = 4 if quick else 10
    all_rows = []

    for domain in DOMAINS:
        all_rows = []
        for page in range(max_pages):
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
                resp = requests.post(domain, data=payload, headers=COMMON_HEADERS, timeout=timeout)
                if resp.status_code != 200:
                    break
                data = resp.json()
            except Exception:
                break
            if not isinstance(data, dict):
                break
            rows = data.get("list") or []
            if not rows:
                break
            for r in rows:
                if isinstance(r, (list, tuple)) and len(r) >= 3:
                    all_rows.append([r[0], r[1], r[2]])
            if len(rows) < page_size or len(all_rows) >= 800:
                break
        if all_rows:
            break
    return _norm_df(all_rows)

def _last_weekday(d):
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d

def default_base_date():
    return _last_weekday((datetime.utcnow() + timedelta(hours=8)).date()).strftime("%Y-%m-%d")

def default_prev_date(base_str):
    d = datetime.strptime(base_str, "%Y-%m-%d").date() - timedelta(days=1)
    return _last_weekday(d).strftime("%Y-%m-%d")

@st.cache_data(ttl=300, show_spinner=False)
def fetch_strength_range(base_date_str, days=5):
    valid_days = []
    cur = datetime.strptime(base_date_str, "%Y-%m-%d").date()
    for _ in range(20):
        if len(valid_days) >= days:
            break
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            d_df = fetch_strength(ds, quick=False)
            if not d_df.empty:
                valid_days.append(ds)
        cur -= timedelta(days=1)

    if not valid_days:
        return pd.DataFrame(columns=["code", "name", "sum_strength"])

    name_map, sum_map = {}, {}
    for d in valid_days:
        df_d = fetch_strength(d)
        for _, r in df_d.iterrows():
            key = r["code"] or r["name"]
            name_map[key] = r["name"]
            sum_map[key] = sum_map.get(key, 0.0) + r["strength"]

    rows = [{"code": k, "name": name_map[k], "sum_strength": v} for k, v in sum_map.items()]
    res = pd.DataFrame(rows)
    if res.empty:
        return pd.DataFrame(columns=["code", "name", "sum_strength"])
    return res.sort_values("sum_strength", ascending=False).reset_index(drop=True)

# ==================== 页面初始化 ====================
st.title("📊 开盘啦概念板块强度筛选（表格模式）")

if "base_date" not in st.session_state:
    st.session_state.base_date = default_base_date()
if "prev_date" not in st.session_state:
    st.session_state.prev_date = default_prev_date(st.session_state.base_date)

with st.sidebar:
    st.subheader("📅 日期设置")
    base_date = st.text_input("基准交易日", value=st.session_state.base_date)
    prev_date = st.text_input("上一交易日", value=st.session_state.prev_date)
    if st.button("🔄 自动拉取并刷新", use_container_width=True):
        st.cache_data.clear()
        st.session_state.base_date = base_date
        st.session_state.prev_date = prev_date
        st.session_state.pop("loaded_key", None)
        st.rerun()

# ==================== 自动拉取（失败不阻塞，直接进入表格） ====================
with st.spinner("尝试拉取开盘啦数据..."):
    df_today_all = fetch_strength(base_date)
    df_prev_all = fetch_strength(prev_date)
    df_5d_all = fetch_strength_range(base_date, days=5)

api_ok = (not df_today_all.empty) and (not df_5d_all.empty)

if api_ok:
    st.success(f"已自动拉取：今日 {len(df_today_all)} 个概念、5日区间 {len(df_5d_all)} 个概念。可在下方表格直接修改。")
else:
    st.warning("云端直连开盘啦受限，已切换为纯表格填写模式：直接在表1、表2的单元格里填/改即可。")

# ==================== 生成表格初始数据 ====================
def build_today_template(df_t_all, df_p_all):
    if not df_t_all.empty:
        top10 = df_t_all.sort_values("strength", ascending=False).head(10).reset_index(drop=True)
        prev_map = dict(zip(df_p_all["name"], df_p_all["strength"])) if not df_p_all.empty else {}
        return pd.DataFrame({
            "今日排名": range(1, len(top10) + 1),
            "代码": top10["code"],
            "板块名称": top10["name"],
            "今日日内强度": top10["strength"].round(0),
            "昨日日内强度": top10["name"].map(prev_map).round(0),
        })
    # 接口失败：给10行空白表格模板
    return pd.DataFrame({
        "今日排名": range(1, 11),
        "代码": [""] * 10,
        "板块名称": [""] * 10,
        "今日日内强度": [np.nan] * 10,
        "昨日日内强度": [np.nan] * 10,
    })

def build_5d_template(df_5d):
    if not df_5d.empty:
        top10 = df_5d.sort_values("sum_strength", ascending=False).head(10).reset_index(drop=True)
        return pd.DataFrame({
            "5日排名": range(1, len(top10) + 1),
            "代码": top10["code"],
            "板块名称": top10["name"],
            "5日区间强度": top10["sum_strength"].round(0),
        })
    return pd.DataFrame({
        "5日排名": range(1, 11),
        "代码": [""] * 10,
        "板块名称": [""] * 10,
        "5日区间强度": [np.nan] * 10,
    })

load_key = f"{base_date}|{prev_date}|{'api' if api_ok else 'manual'}"
if st.session_state.get("loaded_key") != load_key:
    st.session_state["loaded_key"] = load_key
    st.session_state["today_df"] = build_today_template(df_today_all, df_prev_all)
    st.session_state["five_df"] = build_5d_template(df_5d_all)

# ==================== 表1：今日日内强度前10（表格可编辑） ====================
st.subheader("① 表1：今日概念板块日内强度前10 + 昨日强度（直接改单元格/增删行）")
st.caption("列：今日排名、代码、板块名称、今日日内强度、昨日日内强度。支持直接增删行。")

edited_today = st.data_editor(
    st.session_state["today_df"],
    num_rows="dynamic",
    use_container_width=True,
    key="editor_today_table",
    column_config={
        "今日排名": st.column_config.NumberColumn("今日排名", min_value=1, step=1),
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "今日日内强度": st.column_config.NumberColumn("今日日内强度", step=1),
        "昨日日内强度": st.column_config.NumberColumn("昨日日内强度", step=1),
    },
    hide_index=True,
)

# ==================== 表2：5日区间强度前10（独立表，可编辑） ====================
st.subheader("② 表2：5日概念板块区间强度前10（独立表，直接改单元格/增删行）")
st.caption("与表1独立，不必一一对应；由最近5个交易日强度累加或手动填入开盘啦5日区间强度。")

edited_five = st.data_editor(
    st.session_state["five_df"],
    num_rows="dynamic",
    use_container_width=True,
    key="editor_five_table",
    column_config={
        "5日排名": st.column_config.NumberColumn("5日排名", min_value=1, step=1),
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "5日区间强度": st.column_config.NumberColumn("5日区间强度", step=1),
    },
    hide_index=True,
)

# ==================== 清洗与计算 ====================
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
df_f = df_f.dropna(subset=["5日区间强度"]).copy()

if df_t.empty:
    st.info("请在表1中至少填入一行有效数据（板块名称 + 今日日内强度）。")
    st.stop()

# 计算今日排名（若手填排名优先，也可按强度自动排）
df_t["自动今日排名"] = df_t["今日日内强度"].rank(ascending=False, method="min").astype(int)
df_t["今日排名_使用"] = df_t["自动今日排名"]
df_t["差值"] = df_t["今日日内强度"] - df_t["昨日日内强度"]

# 5日表排名与门槛
if not df_f.empty:
    df_f["自动5日排名"] = df_f["5日区间强度"].rank(ascending=False, method="min").astype(int)
    df_f = df_f.sort_values("5日区间强度", ascending=False).reset_index(drop=True)
    threshold_5d_10 = df_f["5日区间强度"].iloc[9] if len(df_f) >= 10 else np.nan
else:
    df_f["自动5日排名"] = pd.Series(dtype=float)
    threshold_5d_10 = np.nan

# 映射5日强度到表1
map_5d = dict(zip(df_f["板块名称"], df_f["5日区间强度"])) if not df_f.empty else {}
rank_5d = dict(zip(df_f["板块名称"], df_f["自动5日排名"])) if not df_f.empty else {}
# 如果API拉取了全量，作为兜底
full_5d = dict(zip(df_5d_all["name"], df_5d_all["sum_strength"])) if not df_5d_all.empty else {}

df_t["5日区间强度"] = df_t["板块名称"].apply(lambda x: map_5d.get(x, full_5d.get(x, np.nan)))
df_t["5日排名"] = df_t["板块名称"].apply(lambda x: rank_5d.get(x, np.nan))

# ==================== 逐项条件判断 ====================
st.subheader("③ 条件门槛（默认：今日>1500，5日>5000，差值550~6500）")
c1, c2, c3, c4 = st.columns(4)
with c1:
    min_today = st.number_input("日内强度 >", value=1500, step=100)
with c2:
    min_5d = st.number_input("5日区间强度 >", value=5000, step=100)
with c3:
    min_diff = st.number_input("差值 >", value=550, step=50)
with c4:
    max_diff = st.number_input("差值 <", value=6500, step=100)

# 条件1：日内排名前10 且 > 1500
cond1 = (df_t["今日排名_使用"] <= 10) & (df_t["今日日内强度"] > min_today)

# 条件2：5日区间强度 > 5000 且 大于前10（属于5日前10 或 大于第10名门槛）
cond_5d_val = df_t["5日区间强度"] > min_5d
if pd.notna(threshold_5d_10):
    cond_5d_gt = (df_t["5日区间强度"] > threshold_5d_10) | (df_t["5日排名"] <= 10)
else:
    cond_5d_gt = df_t["5日排名"] <= 10
cond2 = cond_5d_val & cond_5d_gt & df_t["5日区间强度"].notna()

# 条件3：差值在 550~6500
cond3 = (df_t["差值"] > min_diff) & (df_t["差值"] < max_diff)

df_t["条件1_日内前10且>1500"] = np.where(cond1, "✅", "❌")
df_t["条件2_5日>5000且前10"] = np.where(cond2, "✅", "❌")
df_t["条件3_差值550~6500"] = np.where(cond3, "✅", "❌")
df_t["重点关注"] = cond1 & cond2 & cond3
df_t["重点标注"] = np.where(df_t["重点关注"], "★重点", "")

# ==================== 表3：合并判断结果（高亮） ====================
st.subheader("④ 表3：合并判断与重点标注结果（黄底红字加粗=全部满足）")
if pd.notna(threshold_5d_10):
    st.caption(f"表2第10名5日区间强度门槛：{threshold_5d_10:.0f}")
else:
    st.caption("表2不足10行，5日“大于前10”暂按 5日排名<=10 判断。")

display_cols = [
    "今日排名_使用", "板块名称", "今日日内强度", "昨日日内强度", "差值",
    "5日区间强度", "5日排名",
    "条件1_日内前10且>1500", "条件2_5日>5000且前10", "条件3_差值550~6500",
    "重点标注"
]
out = df_t[display_cols].rename(columns={"今日排名_使用": "今日排名"}).sort_values(
    "今日日内强度", ascending=False
).reset_index(drop=True)

def highlight_row(row):
    if str(row["重点标注"]) == "★重点":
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

focus = out[out["重点标注"] == "★重点"]
if not focus.empty:
    st.success(f"✅ 满足全部条件的板块共 {len(focus)} 个：")
    st.dataframe(focus, use_container_width=True, hide_index=True)
else:
    st.info("暂无同时满足全部条件的板块。请确认表1的昨日强度、表2的5日区间强度已填全。")

st.download_button(
    "⬇️ 下载结果CSV",
    out.to_csv(index=False).encode("utf-8-sig"),
    f"开盘啦表格筛选结果_{base_date}.csv",
    "text/csv",
)