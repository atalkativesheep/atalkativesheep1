import numpy as np
import pandas as pd
import requests
import streamlit as st
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


st.set_page_config(page_title="开盘啦强度双表独立筛选", layout="wide")
st.title("📊 开盘啦概念板块强度筛选（日内前10 + 5日区间前10 独立版）")

TZ = ZoneInfo("Asia/Shanghai")

# ==================== 接口配置 ====================
BOARD_DOMAINS = [
    "https://apphwhq.longhuvip.com/w1/api/index.php",
    "https://apphis.longhuvip.com/w1/api/index.php",
    "https://apphq.longhuvip.com/w1/api/index.php",
    "https://apphwshhq.longhuvip.com/w1/api/index.php",
]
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
@st.cache_data(ttl=300, show_spinner=False)
def fetch_intraday_strength(date_str, page_size=20, max_pages=20):
    all_rows = []
    for domain in BOARD_DOMAINS:
        all_rows = []
        ok = True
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
                resp = requests.post(domain, data=payload, headers=COMMON_HEADERS, timeout=15)
                if resp.status_code != 200:
                    ok = False
                    break
                data = resp.json()
            except Exception:
                ok = False
                break

            rows = _extract_rows(data)
            if not rows:
                break
            valid_on_page = 0
            for r in rows:
                if isinstance(r, (list, tuple)) and len(r) >= 3:
                    code = _clean(r[0])
                    name = _clean(r[1])
                    strength = _to_float(r[2])
                    # 某些域名对不可用日期会返回 ["0","",0] 占位行，不能当有效数据。
                    if len(code) == 6 and code.isdigit() and name and not np.isnan(strength):
                        all_rows.append([code, name, strength])
                        valid_on_page += 1
            if valid_on_page == 0:
                break
            if len(rows) < page_size or len(all_rows) >= 800:
                break
            page += 1
        if all_rows and ok:
            break

    if not all_rows:
        return pd.DataFrame(columns=["code", "name", "strength"])
    df = pd.DataFrame(all_rows, columns=["code", "name", "strength"])
    df = df[(df["name"] != "") & df["strength"].notna()].drop_duplicates(subset=["name"])
    return df.sort_values("strength", ascending=False).reset_index(drop=True)


# ==================== 交易日探测 ====================
def probe_valid_date(date_str):
    df = fetch_intraday_strength(date_str, page_size=20, max_pages=1)
    return not df.empty


def get_latest_date():
    cur = datetime.now(TZ).date()
    for _ in range(20):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            df = fetch_intraday_strength(ds, page_size=20, max_pages=1)
            # 开盘前可能返回全 0 占位数据，这时回退到上一交易日。
            if not df.empty and float(df["strength"].fillna(0).max()) > 0:
                return ds
        cur -= timedelta(days=1)
    return datetime.now(TZ).date().strftime("%Y-%m-%d")


def get_prev_date(base_str):
    cur = datetime.strptime(base_str, "%Y-%m-%d").date() - timedelta(days=1)
    for _ in range(20):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            if probe_valid_date(ds):
                return ds
        cur -= timedelta(days=1)
    return cur.strftime("%Y-%m-%d")


def get_5d_start_date(end_str, n_days=5):
    cur = datetime.strptime(end_str, "%Y-%m-%d").date()
    count = 0
    for _ in range(40):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            if probe_valid_date(ds):
                count += 1
                if count == n_days:
                    return ds
        cur -= timedelta(days=1)
    return (
        datetime.strptime(end_str, "%Y-%m-%d").date()
        - timedelta(days=n_days + 3)
    ).strftime("%Y-%m-%d")


# ==================== 接口B：5日区间强度 ====================
@st.cache_data(ttl=300, show_spinner=False)
def fetch_5d_range_strength(base_date_str, days=5):
    """正确接口：a=GetInterviewsByDateZS, c=StockLineData, Type=9, List[11]=区间强度"""
    d_end = base_date_str
    d_start = get_5d_start_date(base_date_str, days)
    page_size = 20
    max_pages = 20

    for domain in INTERVAL_DOMAINS:
        all_rows = []
        ok = True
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
                resp = requests.post(domain, data=payload, headers=COMMON_HEADERS, timeout=15)
                if resp.status_code != 200:
                    ok = False
                    break
                data = resp.json()
            except Exception:
                ok = False
                break

            rows = _extract_rows(data)
            if not rows:
                break
            valid_on_page = 0
            for r in rows:
                if isinstance(r, (list, tuple)) and len(r) >= 12:
                    code = _clean(r[0])
                    name = _clean(r[1])
                    strength = _to_float(r[11])
                    if len(code) == 6 and code.isdigit() and name and not np.isnan(strength):
                        all_rows.append([code, name, strength])
                        valid_on_page += 1
            if valid_on_page == 0:
                break
            if len(rows) < page_size or len(all_rows) >= 800:
                break
            page += 1
        if all_rows and ok:
            break

    if not all_rows:
        return pd.DataFrame(columns=["code", "name", "range_strength"])
    df = pd.DataFrame(all_rows, columns=["code", "name", "range_strength"])
    df = df[df["name"] != ""].drop_duplicates(subset=["name"])
    return df.sort_values("range_strength", ascending=False).reset_index(drop=True)


# ==================== 短期主题板块统计 ====================
@st.cache_data(ttl=300, show_spinner=False)
def fetch_short_term_themes(base_date_str, lookback_days=10, top_n=10, min_appearances=3):
    """统计最近 lookback_days 个有效交易日内，每日日内强度前 top_n 的出现次数。

    仅作参考统计，不参与重点板块/重点股票筛选。
    """
    counts = {}
    names = {}
    dates = {}
    used_dates = []
    cur = datetime.strptime(base_date_str, "%Y-%m-%d").date()
    for _ in range(45):
        if cur.weekday() < 5:
            ds = cur.strftime("%Y-%m-%d")
            df = fetch_intraday_strength(ds, page_size=20, max_pages=1)
            if not df.empty and float(df["strength"].fillna(0).max()) > 0:
                top = df.sort_values("strength", ascending=False).head(int(top_n))
                used_dates.append(ds)
                for _, row in top.iterrows():
                    code = str(row["code"])
                    counts[code] = counts.get(code, 0) + 1
                    names.setdefault(code, str(row["name"]))
                    dates.setdefault(code, []).append(ds)
                if len(used_dates) >= int(lookback_days):
                    break
        cur -= timedelta(days=1)

    rows = []
    for code, count in counts.items():
        if count >= int(min_appearances):
            rows.append({
                "代码": code,
                "板块名称": names.get(code, ""),
                "近10日出现次数": int(count),
                "出现日期": "、".join(sorted(dates.get(code, []))),
            })
    rows.sort(key=lambda x: (-x["近10日出现次数"], x["代码"]))
    df = pd.DataFrame(rows, columns=["代码", "板块名称", "近10日出现次数", "出现日期"])
    meta = {
        "lookback_days": int(lookback_days),
        "top_n": int(top_n),
        "min_appearances": int(min_appearances),
        "days_used": len(used_dates),
        "dates_used": sorted(used_dates),
        "complete": len(used_dates) >= int(lookback_days),
    }
    return df, meta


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

with st.sidebar:
    st.caption(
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
    if api_5d_ok else pd.DataFrame(columns=["code", "name", "range_strength"])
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
st.caption("满足“原规则”或“新增规则”任意一组即标为重点；两组互不要求同时满足。")
top_n = 10

c1, c2, c3, c4 = st.columns(4)
with c1:
    min_today = st.number_input("原规则：今日日内强度 >", value=1500, step=100)
with c2:
    min_5d = st.number_input("5日区间强度 >（两规则共用）", value=5000, step=100)
with c3:
    min_diff = st.number_input("原规则：差值 >", value=550, step=50)
with c4:
    max_diff = st.number_input("原规则：差值 <", value=6350, step=50)

a1, a2, a3, a4 = st.columns(4)
with a1:
    alt_min_strength = st.number_input("新增规则：昨日/今日强度均 >", value=2000, step=100)
with a2:
    alt_max_strength = st.number_input("新增规则：昨日/今日强度均 <", value=5500, step=100)
with a3:
    alt_max_diff = st.number_input("新增规则：差值 <", value=1000, step=50)
with a4:
    alt_prev_tolerance = st.number_input("新增规则：今日强度 ≥ 昨日强度 -", value=250, step=50)

has_required = df_t["昨日日内强度"].notna() & df_t["5日区间强度"].notna()
cond_rank = df_t["今日排名"] <= top_n

if pd.notna(threshold_5d_10):
    cond_5d_gt = df_t["5日区间强度"] > threshold_5d_10
    cond_5d_ge = df_t["5日区间强度"] >= threshold_5d_10
else:
    cond_5d_gt = df_t["5日排名"] <= top_n
    cond_5d_ge = df_t["5日排名"] <= top_n

# 原规则：差值 550<d<6350，5日>5000且严格大于第10名门槛。
rule_primary = (
    cond_rank
    & (df_t["今日日内强度"] > min_today)
    & (df_t["差值"] > min_diff)
    & (df_t["差值"] < max_diff)
    & (df_t["5日区间强度"] > min_5d)
    & cond_5d_gt
    & has_required
)

# 新增规则：昨日/今日强度均在(2000,5500)，今日>=昨日-250，差值<1000，
# 今日5日区间强度>5000且>=第10名门槛。
rule_alt = (
    cond_rank
    & (df_t["今日日内强度"] > alt_min_strength)
    & (df_t["今日日内强度"] < alt_max_strength)
    & (df_t["昨日日内强度"] > alt_min_strength)
    & (df_t["昨日日内强度"] < alt_max_strength)
    & (df_t["今日日内强度"] >= df_t["昨日日内强度"] - alt_prev_tolerance)
    & (df_t["差值"] < alt_max_diff)
    & (df_t["5日区间强度"] > min_5d)
    & cond_5d_ge
    & has_required
)

df_t["原规则通过"] = rule_primary.fillna(False).astype(bool)
df_t["新增规则通过"] = rule_alt.fillna(False).astype(bool)
df_t["重点关注"] = df_t["原规则通过"] | df_t["新增规则通过"]
df_t["命中规则"] = np.select(
    [df_t["原规则通过"] & df_t["新增规则通过"], df_t["原规则通过"], df_t["新增规则通过"]],
    ["原规则+新增规则", "原规则", "新增规则"],
    default="",
)

st.subheader("④ 结果表（黄底红字加粗 = 全部重点关注）")
if pd.notna(threshold_5d_10):
    st.caption(
        f"表2第10名5日区间强度门槛：{threshold_5d_10:.0f}"
        "（原规则要求 > 门槛；新增规则要求 ≥ 门槛）"
    )
else:
    st.caption("表2不足10行，5日“前10”按5日排名<=10判断。")

display_cols = [
    "今日排名", "板块名称", "今日日内强度", "昨日日内强度",
    "差值", "5日区间强度", "5日排名", "重点关注", "命中规则",
]
out = df_t[display_cols].sort_values("今日日内强度", ascending=False).reset_index(drop=True)


def highlight_row(row):
    if bool(row["重点关注"]):
        return ["background-color: #FFF3CD; color: #B00020; font-weight: bold"] * len(row)
    return [""] * len(row)


styled = out.style.apply(highlight_row, axis=1).format(
    {
        "今日日内强度": "{:.0f}",
        "昨日日内强度": "{:.0f}",
        "差值": "{:+.0f}",
        "5日区间强度": "{:.0f}",
        "5日排名": "{:.0f}",
    },
    na_rep="—",
)
st.dataframe(styled, use_container_width=True, hide_index=True)

focus = out[out["重点关注"]]
if not focus.empty:
    st.success(f"✅ 重点标注板块：{len(focus)} 个")
    st.dataframe(focus, use_container_width=True, hide_index=True)
else:
    st.info("暂无同时满足任一规则的重点板块（确保表1昨日强度、表2对应5日区间强度已填全）。")

st.download_button(
    "⬇️ 下载结果CSV",
    out.to_csv(index=False).encode("utf-8-sig"),
    f"开盘啦筛选_{base_date}.csv",
    "text/csv",
)

st.subheader("⑤ 短期主题板块（近10日参考，不作为选股重点板块）")
st.caption(
    "统计近10个有效交易日内，每日日内强度前10中同一概念板块出现的次数；"
    "出现次数≥3次单独列出，仅作为参考依据，不参与重点板块/重点股票筛选。"
)
short_min = st.number_input(
    "短期主题：近10日出现次数 ≥", min_value=1, max_value=10, value=3, step=1, key="short_min_appear"
)
try:
    with st.spinner("正在统计近10日短期主题板块..."):
        short_df, short_meta = fetch_short_term_themes(
            base_date, lookback_days=10, top_n=10, min_appearances=int(short_min)
        )
    if short_meta.get("days_used", 0) < 10:
        st.caption(f"提示：仅统计到 {short_meta.get('days_used', 0)} 个有效交易日的数据。")
    if short_df.empty:
        st.info("近10个交易日内没有出现次数达到门槛的短期主题板块。")
    else:
        st.dataframe(short_df, use_container_width=True, hide_index=True)
        st.download_button(
            "⬇️ 下载短期主题CSV",
            short_df.to_csv(index=False).encode("utf-8-sig"),
            f"开盘啦短期主题_{base_date}.csv",
            "text/csv",
            key="dl_short_themes",
        )
except Exception as exc:
    st.warning(f"短期主题板块统计暂不可用：{exc}")

st.caption("数据来源：开盘啦 APP 板块强度/5日区间强度接口。仅作盘中候选池筛选，不构成交易建议。企业微信里的“题材库风格”重点股票表格图片由本地 Python 系统推送；本页面负责板块强度、重点标注与短期主题参考。")