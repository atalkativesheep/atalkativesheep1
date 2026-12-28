import streamlit as st
import pandas as pd
import numpy as np
import requests
import time
from datetime import datetime, timedelta, date

st.set_page_config(page_title="开盘啦概念板块强度筛选", layout="wide")

# ==================== 开盘啦接口配置 ====================
DOMAINS = [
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

def get_proxies():
    """可选：在 Streamlit Cloud Secrets 中配置 PROXY_URL / PROXY_HTTP / PROXY_HTTPS"""
    try:
        if "PROXY_URL" in st.secrets and st.secrets["PROXY_URL"]:
            u = st.secrets["PROXY_URL"]
            return {"http": u, "https": u}
        p = {}
        if st.secrets.get("PROXY_HTTP"):
            p["http"] = st.secrets["PROXY_HTTP"]
        if st.secrets.get("PROXY_HTTPS"):
            p["https"] = st.secrets["PROXY_HTTPS"]
        return p or None
    except Exception:
        return None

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
    df = df[df["name"] != ""].dropna(subset=["strength"]).copy()
    return df

# ==================== 1. 获取单日概念板块强度 ====================
@st.cache_data(ttl=300, show_spinner=False)
def fetch_strength(date_str, page_size=30, max_pages=35, probe_only=False):
    if probe_only:
        page_size = 5
        max_pages = 1

    proxies = get_proxies()
    timeout = 5 if probe_only else 12
    all_rows = []
    logs = []

    for domain in DOMAINS:
        all_rows = []
        domain_dead = False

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

            data = None
            for attempt in range(2):
                try:
                    resp = requests.post(
                        domain,
                        data=payload,
                        headers=COMMON_HEADERS,
                        timeout=timeout,
                        proxies=proxies,
                    )
                    if resp.status_code != 200:
                        logs.append(f"{domain} HTTP {resp.status_code} date={date_str}")
                        time.sleep(0.6)
                        continue
                    data = resp.json()
                    break
                except Exception as e:
                    logs.append(f"{domain} ERR {str(e)[:90]} date={date_str}")
                    time.sleep(0.6)

            if not isinstance(data, dict):
                domain_dead = True
                break

            rows = data.get("list") or data.get("List") or []
            if not rows:
                logs.append(f"{domain} empty list date={date_str} key={str(data)[:60]}")
                break

            for raw in rows:
                if isinstance(raw, (list, tuple)) and len(raw) >= 3:
                    all_rows.append([raw[0], raw[1], raw[2]])
                elif isinstance(raw, dict):
                    c = raw.get("code") or raw.get("Code") or ""
                    n = raw.get("name") or raw.get("Name") or ""
                    s = raw.get("strength") or raw.get("Strength")
                    if n != "" and s is not None:
                        all_rows.append([c, n, s])

            if len(rows) < page_size or len(all_rows) >= 800:
                break

        if all_rows:
            break
        if domain_dead:
            continue

    df = _normalize_df(all_rows)
    return df, logs[-8:]

# ==================== 2. 探测交易日（轻量探测，防止云端卡死） ====================
def probe_trade_date(date_str):
    df, logs = fetch_strength(date_str, probe_only=True)
    if df is not None and not df.empty:
        return "ok", logs
    joined = " ".join(logs)
    if any(k in joined for k in ["ERR", "Timeout", "403", "502", "503", "Proxy", "refused"]):
        return "network", logs
    return "empty", logs

def _last_weekday(d: date):
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d

@st.cache_data(ttl=3600, show_spinner=False)
def get_latest_trade_date(now_date_str=None):
    if now_date_str:
        cur = datetime.strptime(now_date_str, "%Y-%m-%d").date()
    else:
        # 云端时区通常为 UTC，换算成北京时间日期更稳
        cur = (datetime.utcnow() + timedelta(hours=8)).date()

    net_fail = 0
    for _ in range(15):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            status, _logs = probe_trade_date(ds)
            if status == "ok":
                return ds
            if status == "network":
                net_fail += 1
                if net_fail >= 2:
                    break
        cur -= timedelta(days=1)

    return _last_weekday((datetime.utcnow() + timedelta(hours=8)).date()).strftime("%Y-%m-%d")

@st.cache_data(ttl=3600, show_spinner=False)
def get_prev_trade_date(base_date_str):
    cur = datetime.strptime(base_date_str, "%Y-%m-%d").date() - timedelta(days=1)
    net_fail = 0
    for _ in range(15):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            status, _logs = probe_trade_date(ds)
            if status == "ok":
                return ds
            if status == "network":
                net_fail += 1
                if net_fail >= 2:
                    break
        cur -= timedelta(days=1)
    return _last_weekday(datetime.strptime(base_date_str, "%Y-%m-%d").date() - timedelta(days=1)).strftime("%Y-%m-%d")

# ==================== 3. 获取5日区间强度（5个交易日累加） ====================
@st.cache_data(ttl=300, show_spinner=False)
def fetch_strength_range_avg(base_date_str, days=5):
    valid_days = []
    cur = datetime.strptime(base_date_str, "%Y-%m-%d").date()
    net_fail = 0

    for _ in range(20):
        if len(valid_days) >= days:
            break
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            d_df, d_logs = fetch_strength(ds)
            if d_df is not None and not d_df.empty:
                valid_days.append(ds)
                net_fail = 0
            else:
                joined = " ".join(d_logs)
                if any(k in joined for k in ["ERR", "Timeout", "403", "502", "503"]):
                    net_fail += 1
                    if net_fail >= 2:
                        break
        cur -= timedelta(days=1)

    if not valid_days:
        return pd.DataFrame(columns=["code", "name", "sum_strength", "rank_5d"])

    name_map = {}
    sum_map = {}
    for d in valid_days:
        df_d, _ = fetch_strength(d)
        if df_d.empty:
            continue
        for _, r in df_d.iterrows():
            c = r["code"]
            n = r["name"]
            s = r["strength"]
            if c == "":
                c = n  # 缺代码时用名称兜底作为key
            name_map[c] = n
            sum_map[c] = sum_map.get(c, 0.0) + (s if not pd.isna(s) else 0.0)

    out = [{"code": c, "name": name_map[c], "sum_strength": v} for c, v in sum_map.items()]
    res = pd.DataFrame(out, columns=["code", "name", "sum_strength"])
    if res.empty:
        return pd.DataFrame(columns=["code", "name", "sum_strength", "rank_5d"])

    res = res.sort_values("sum_strength", ascending=False).reset_index(drop=True)
    res["rank_5d"] = res["sum_strength"].rank(ascending=False, method="min").astype(int)
    return res

# ==================== 页面初始化 ====================
st.title("📊 开盘啦概念板块强度筛选（日内前10 + 5日区间前10）")

if "base_date" not in st.session_state:
    st.session_state.base_date = get_latest_trade_date()
if "prev_date" not in st.session_state:
    st.session_state.prev_date = get_prev_trade_date(st.session_state.base_date)

with st.sidebar:
    st.subheader("📅 日期与设置")
    base_date = st.text_input("基准交易日", value=st.session_state.base_date)
    prev_date = st.text_input("上一交易日", value=st.session_state.prev_date)

    if st.button("🔄 重新拉取最新数据", use_container_width=True):
        st.cache_data.clear()
        st.session_state.base_date = get_latest_trade_date()
        st.session_state.prev_date = get_prev_trade_date(st.session_state.base_date)
        st.session_state.pop("loaded_date", None)
        st.rerun()

    manual_mode = st.checkbox("手动粘贴/编辑模式", value=False,
                              help="云端接口被限制时勾选，可直接粘贴或编辑两张表")
    proxy_info = get_proxies()
    st.caption("代理状态：" + ("已配置" if proxy_info else "未配置（直连）"))

# ==================== 拉取数据 ====================
with st.spinner("正在拉取今日、昨日及5日区间强度..."):
    df_today_all, today_logs = fetch_strength(base_date)
    df_prev_all, prev_logs = fetch_strength(prev_date)
    df_5d_all = fetch_strength_range_avg(base_date, days=5)

api_failed = df_today_all.empty or df_5d_all.empty

if api_failed:
    st.warning(
        "部分或全部接口未返回数据。Streamlit Cloud 服务器多为海外 IP，开盘啦接口可能对机房 IP 限流或拒绝连接。"
        "可在 Secrets 配置国内代理，或勾选左侧「手动粘贴/编辑模式」直接粘贴数据继续筛选。"
    )
    with st.expander("查看 API 诊断日志", expanded=False):
        st.write("今日接口日志：", today_logs)
        st.write("昨日接口日志：", prev_logs)

# ==================== 整理两张初始表 ====================
if not df_today_all.empty:
    today_top10 = df_today_all.sort_values("strength", ascending=False).head(10).reset_index(drop=True)
    prev_map = dict(zip(df_prev_all["name"], df_prev_all["strength"])) if not df_prev_all.empty else {}
    today_init = pd.DataFrame({
        "代码": today_top10["code"],
        "板块名称": today_top10["name"],
        "今日日内强度": today_top10["strength"],
        "昨日日内强度": today_top10["name"].map(prev_map),
    })
else:
    today_init = pd.DataFrame({
        "代码": [""] * 10,
        "板块名称": [f"待填板块{i+1}" for i in range(10)],
        "今日日内强度": [np.nan] * 10,
        "昨日日内强度": [np.nan] * 10,
    })

if not df_5d_all.empty:
    five_top10 = df_5d_all.sort_values("sum_strength", ascending=False).head(10).reset_index(drop=True)
    five_init = pd.DataFrame({
        "代码": five_top10["code"],
        "板块名称": five_top10["name"],
        "5日区间强度": five_top10["sum_strength"],
    })
else:
    five_init = pd.DataFrame({
        "代码": [""] * 10,
        "板块名称": [f"待填5日板块{i+1}" for i in range(10)],
        "5日区间强度": [np.nan] * 10,
    })

# 当日期变化或刷新时重置编辑表
if st.session_state.get("loaded_date") != f"{base_date}|{prev_date}":
    st.session_state["loaded_date"] = f"{base_date}|{prev_date}"
    st.session_state["today_df"] = today_init
    st.session_state["five_df"] = five_init

# ==================== 手动粘贴兜底 ====================
if manual_mode or api_failed:
    with st.expander("📋 手动粘贴数据（格式：板块名称,强度1,强度2）", expanded=api_failed):
        c_p1, c_p2 = st.columns(2)
        with c_p1:
            paste_today = st.text_area(
                "今日日内强度（板块名称,今日强度,昨日强度）",
                height=150,
                placeholder="机器人概念,5011,3974\n光通信,3140,2800",
                key="paste_today"
            )
            if st.button("应用今日粘贴", key="btn_apply_today") and paste_today.strip():
                rows = []
                for line in paste_today.strip().splitlines():
                    parts = [x.strip() for x in line.replace("，", ",").split(",")]
                    if len(parts) >= 2:
                        name = parts[0]
                        today_v = _to_float(parts[1])
                        prev_v = _to_float(parts[2]) if len(parts) >= 3 else np.nan
                        if name and pd.notna(today_v):
                            rows.append({"代码": "", "板块名称": name, "今日日内强度": today_v, "昨日日内强度": prev_v})
                if rows:
                    st.session_state["today_df"] = pd.DataFrame(rows)
                    st.rerun()

        with c_p2:
            paste_5d = st.text_area(
                "5日区间强度（板块名称,5日区间强度）",
                height=150,
                placeholder="机器人概念,12500\n光通信,9800",
                key="paste_5d"
            )
            if st.button("应用5日粘贴", key="btn_apply_5d") and paste_5d.strip():
                rows = []
                for line in paste_5d.strip().splitlines():
                    parts = [x.strip() for x in line.replace("，", ",").split(",")]
                    if len(parts) >= 2:
                        name = parts[0]
                        v = _to_float(parts[1])
                        if name and pd.notna(v):
                            rows.append({"代码": "", "板块名称": name, "5日区间强度": v})
                if rows:
                    st.session_state["five_df"] = pd.DataFrame(rows)
                    st.rerun()

# ==================== 表1：今日日内强度前10（可编辑） ====================
st.subheader("① 表1：今日概念板块日内强度前10（可增删改，昨日强度可改）")
st.caption(f"基准日：{base_date} | 对比日：{prev_date}")

edited_today = st.data_editor(
    st.session_state["today_df"],
    num_rows="dynamic",
    use_container_width=True,
    key="editor_today",
    column_config={
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "今日日内强度": st.column_config.NumberColumn("今日日内强度", step=1),
        "昨日日内强度": st.column_config.NumberColumn("昨日日内强度（可改）", step=1),
    },
    hide_index=True,
)

# ==================== 表2：5日区间强度前10（独立表，可编辑） ====================
st.subheader("② 表2：5日概念板块区间强度前10（独立表，可增删改）")
st.caption("由最近5个有效交易日的日内强度累加得到（sum_strength），与表1板块不必一一对应")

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

# ==================== 清洗与计算 ====================
df_t = edited_today.copy()
df_t["板块名称"] = df_t["板块名称"].astype(str).str.strip()
df_t = df_t[(df_t["板块名称"] != "") & (df_t["板块名称"] != "None")].copy()
df_t["今日日内强度"] = pd.to_numeric(df_t["今日日内强度"], errors="coerce")
df_t["昨日日内强度"] = pd.to_numeric(df_t["昨日日内强度"], errors="coerce")
df_t = df_t.dropna(subset=["今日日内强度"]).copy()

if df_t.empty:
    st.info("请先填入今日日内强度（API 拉取或手动粘贴/表格填写）。")
    st.stop()

df_t["今日排名"] = df_t["今日日内强度"].rank(ascending=False, method="min").astype(int)
df_t["差值"] = df_t["今日日内强度"] - df_t["昨日日内强度"]

df_f = edited_five.copy()
df_f["板块名称"] = df_f["板块名称"].astype(str).str.strip()
df_f = df_f[(df_f["板块名称"] != "") & (df_f["板块名称"] != "None")].copy()
df_f["5日区间强度"] = pd.to_numeric(df_f["5日区间强度"], errors="coerce")
df_f = df_f.dropna(subset=["5日区间强度"]).copy()

if not df_f.empty:
    df_f = df_f.sort_values("5日区间强度", ascending=False).reset_index(drop=True)
    df_f["5日排名"] = df_f["5日区间强度"].rank(ascending=False, method="min").astype(int)
    threshold_5d_10 = df_f["5日区间强度"].iloc[9] if len(df_f) >= 10 else np.nan
else:
    df_f["5日排名"] = pd.Series(dtype=float)
    threshold_5d_10 = np.nan

# 5日数据映射（表2优先，全量 df_5d_all 兜底）
map_5d_table = dict(zip(df_f["板块名称"], df_f["5日区间强度"])) if not df_f.empty else {}
rank_5d_table = dict(zip(df_f["板块名称"], df_f["5日排名"])) if not df_f.empty else {}
map_5d_full = dict(zip(df_5d_all["name"], df_5d_all["sum_strength"])) if not df_5d_all.empty else {}
rank_5d_full = dict(zip(df_5d_all["name"], df_5d_all["rank_5d"])) if not df_5d_all.empty else {}

df_t["5日区间强度"] = df_t["板块名称"].apply(lambda x: map_5d_table.get(x, map_5d_full.get(x, np.nan)))
df_t["5日排名"] = df_t["板块名称"].apply(lambda x: rank_5d_table.get(x, rank_5d_full.get(x, np.nan)))

# ==================== 筛选条件 ====================
st.subheader("③ 筛选门槛（按你的要求预置）")
c1, c2, c3, c4 = st.columns(4)
with c1:
    min_today = st.number_input("今日日内强度 >", value=1500, step=100)
with c2:
    min_5d = st.number_input("5日区间强度 >", value=5000, step=100)
with c3:
    min_diff = st.number_input("今日-昨日差值 >", value=550, step=50)
with c4:
    max_diff = st.number_input("今日-昨日差值 <", value=6500, step=100)

mode_5d = st.selectbox(
    "“5日区间强度大于前10”口径",
    [
        "5日排名 <= 10 且 5日区间强度 > 第10名门槛",
        "仅 5日排名 <= 10",
        "仅 5日区间强度 > 第10名门槛",
    ],
    index=0,
)

cond_rank = df_t["今日排名"] <= 10
cond_today = df_t["今日日内强度"] > min_today
cond_5d_val = df_t["5日区间强度"] > min_5d
cond_diff = (df_t["差值"] > min_diff) & (df_t["差值"] < max_diff)
cond_has = df_t["昨日日内强度"].notna() & df_t["5日区间强度"].notna()

cond_5d_rank = df_t["5日排名"] <= 10
if pd.notna(threshold_5d_10):
    cond_5d_gt10 = df_t["5日区间强度"] > threshold_5d_10
else:
    cond_5d_gt10 = df_t["5日区间强度"].notna()

if mode_5d == "5日排名 <= 10 且 5日区间强度 > 第10名门槛":
    cond_5d_extra = cond_5d_rank & cond_5d_gt10
elif mode_5d == "仅 5日排名 <= 10":
    cond_5d_extra = cond_5d_rank
else:
    cond_5d_extra = cond_5d_gt10

df_t["重点关注"] = cond_rank & cond_today & cond_5d_val & cond_diff & cond_has & cond_5d_extra

# ==================== 输出与高亮 ====================
st.subheader("④ 计算结果（黄底红字加粗 = 全部条件满足）")
if pd.notna(threshold_5d_10):
    st.caption(f"表2第10名5日区间强度门槛 = {threshold_5d_10:.0f}")
else:
    st.caption("表2不足10行，未启用第10名门槛对比。")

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
    st.info("当前没有板块同时满足全部条件。请确认昨日日内强度和5日区间强度已填全。")

st.download_button(
    "⬇️ 下载筛选结果 CSV",
    out.to_csv(index=False).encode("utf-8-sig"),
    f"开盘啦强度筛选_{base_date}.csv",
    "text/csv",
)