# app.py
import streamlit as st
import requests
import pandas as pd
from datetime import datetime, timedelta, timezone, date

DOMAINS_TODAY = [
    "https://apphwhq.longhuvip.com/w1/api/index.php",
    "https://apphq.longhuvip.com/w1/api/index.php",
    "https://apphwshhq.longhuvip.com/w1/api/index.php",
]
DOMAINS_HIST = [
    "https://apphis.longhuvip.com/w1/api/index.php",
    "https://apphwhq.longhuvip.com/w1/api/index.php",
    "https://apphq.longhuvip.com/w1/api/index.php",
]

COMMON_HEADERS = {
    "User-Agent": "lhb/5.17.9 (Android; Mobile)",
    "Content-Type": "application/x-www-form-urlencoded",
    "Accept": "application/json, text/plain, */*",
}

# 依次尝试的 ZSType（7原为板块强度，6/0作备用排查）
ZSTYPES_TO_TRY = ["7", "6", "0"]


def china_now():
    return datetime.now(timezone(timedelta(hours=8)))


def china_today_str():
    return china_now().strftime("%Y-%m-%d")


def _parse_rows(all_rows, date_str):
    if not all_rows:
        return pd.DataFrame(columns=["code", "name", "strength", "date"])

    df = pd.DataFrame(all_rows)
    if df.shape[1] < 3:
        return pd.DataFrame(columns=["code", "name", "strength", "date"])

    df = df.rename(columns={0: "code", 1: "name", 2: "strength"})
    df["code"] = df["code"].astype(str)
    df["name"] = df["name"].astype(str)
    df["strength"] = pd.to_numeric(df["strength"], errors="coerce").fillna(0.0)
    df["date"] = date_str
    return df[["code", "name", "strength", "date"]]


@st.cache_data(ttl=300, show_spinner=False)
def fetch_strength(date_str: str, page_size: int = 200):
    """
    返回 (DataFrame, debug_logs)
    已移除概念板块代码前缀过滤，接口返回什么就保留什么。
    """
    urls = DOMAINS_TODAY if date_str == china_today_str() else DOMAINS_HIST
    debug_logs = []

    for url in urls:
        for zstype in ZSTYPES_TO_TRY:
            all_rows = []
            index = 0
            url_failed = False

            while True:
                payload = {
                    "a": "RealRankingInfo",
                    "c": "ZhiShuRanking",
                    "Date": date_str,
                    "Type": "1",
                    "Order": "1",
                    "ZSType": zstype,
                    "Index": str(index),
                    "st": str(page_size),
                    "apiv": "w42",
                    "PhoneOSNew": "1",
                }
                try:
                    r = requests.post(
                        url,
                        data=payload,
                        headers=COMMON_HEADERS,
                        timeout=8,
                    )
                    text_preview = (r.text or "")[:300]
                    try:
                        data_preview = r.json()
                        count_val = data_preview.get("Count", None)
                        errcode_val = data_preview.get("errcode", None)
                    except Exception:
                        count_val = None
                        errcode_val = None

                    debug_logs.append({
                        "url": url,
                        "date": date_str,
                        "zstype": zstype,
                        "index": index,
                        "status": r.status_code,
                        "count": count_val,
                        "errcode": errcode_val,
                        "resp_preview": text_preview,
                    })
                    r.raise_for_status()
                    data = r.json()
                except Exception as e:
                    debug_logs.append({
                        "url": url,
                        "date": date_str,
                        "zstype": zstype,
                        "index": index,
                        "status": "EXCEPTION",
                        "count": None,
                        "errcode": None,
                        "resp_preview": str(e),
                    })
                    url_failed = True
                    break

                rows = data.get("list", [])
                if not rows:
                    break

                all_rows.extend(rows)
                if len(rows) < page_size:
                    break
                index += page_size

            # 拿到任意数据就直接返回（不再做 8010-8018 前缀过滤）
            if all_rows and not url_failed:
                return _parse_rows(all_rows, date_str), debug_logs

    return pd.DataFrame(columns=["code", "name", "strength", "date"]), debug_logs


def probe_trade_date(date_str: str) -> str:
    df, logs = fetch_strength(date_str)
    if not df.empty:
        return "traded"

    if logs and all(
        log.get("status") == "EXCEPTION"
        or (isinstance(log.get("status"), int) and log.get("status") >= 400)
        for log in logs
    ):
        return "network_error"
    return "no_data"


@st.cache_data(ttl=300, show_spinner=False)
def get_latest_trade_pair():
    cur = china_now().date()
    while cur.weekday() >= 5:
        cur -= timedelta(days=1)

    found = []
    network_errors = 0
    check = cur

    for _ in range(25):
        if check.weekday() < 5:
            d_str = check.strftime("%Y-%m-%d")
            status = probe_trade_date(d_str)

            if status == "traded":
                found.append(check)
                network_errors = 0
                if len(found) >= 2:
                    break
            elif status == "network_error":
                network_errors += 1
                if network_errors >= 3:
                    break
            else:
                network_errors = 0

        check -= timedelta(days=1)

    if len(found) >= 2:
        return found[0], found[1]
    elif len(found) == 1:
        return found[0], found[0] - timedelta(days=3)
    else:
        fallback = china_now().date()
        while fallback.weekday() >= 5:
            fallback -= timedelta(days=1)
        return fallback, fallback - timedelta(days=3)


@st.cache_data(ttl=300, show_spinner=False)
def find_previous_trade_date(base_date_str: str) -> date:
    cur = datetime.strptime(base_date_str, "%Y-%m-%d").date() - timedelta(days=1)
    network_errors = 0

    for _ in range(25):
        if cur.weekday() < 5:
            d_str = cur.strftime("%Y-%m-%d")
            status = probe_trade_date(d_str)
            if status == "traded":
                return cur
            elif status == "network_error":
                network_errors += 1
                if network_errors >= 3:
                    break
            else:
                network_errors = 0
        cur -= timedelta(days=1)

    return cur


@st.cache_data(ttl=300, show_spinner=False)
def fetch_5d_strength(base_date_str: str):
    days = []
    cur = datetime.strptime(base_date_str, "%Y-%m-%d").date()
    network_errors = 0

    for _ in range(25):
        if cur.weekday() < 5:
            d_str = cur.strftime("%Y-%m-%d")
            df, logs = fetch_strength(d_str)
            if not df.empty:
                days.append(df)
                network_errors = 0
                if len(days) >= 5:
                    break
            else:
                if logs and all(
                    log.get("status") == "EXCEPTION"
                    or (isinstance(log.get("status"), int) and log.get("status") >= 400)
                    for log in logs
                ):
                    network_errors += 1
                    if network_errors >= 3:
                        break
                else:
                    network_errors = 0
        cur -= timedelta(days=1)

    if not days:
        return pd.DataFrame(columns=["code", "name", "strength_5d"])

    name_map = {}
    sum_map = {}
    for df in days:
        for _, row in df.iterrows():
            c = row["code"]
            name_map[c] = row["name"]
            sum_map[c] = sum_map.get(c, 0.0) + float(row["strength"])

    return pd.DataFrame(
        [{"code": c, "name": name_map[c], "strength_5d": v} for c, v in sum_map.items()]
    )


# ---------- 页面 ----------
st.set_page_config(page_title="开盘啦强度差值排名", layout="wide")
st.title("开盘啦板块强度差值 · 已移除前缀过滤")

if "base_date" not in st.session_state or "prev_date" not in st.session_state:
    with st.spinner("正在自动定位最近成交日…"):
        latest_base, latest_prev = get_latest_trade_pair()
    st.session_state.setdefault("base_date", latest_base)
    st.session_state.setdefault("prev_date", latest_prev)


def reset_to_latest_dates():
    get_latest_trade_pair.clear()
    b, p = get_latest_trade_pair()
    st.session_state["base_date"] = b
    st.session_state["prev_date"] = p


def sync_prev_to_trade_date():
    b = st.session_state["base_date"]
    st.session_state["prev_date"] = find_previous_trade_date(b.strftime("%Y-%m-%d"))


btn1, btn2 = st.columns(2)
btn1.button("🔄 重新定位到最近成交日", on_click=reset_to_latest_dates, use_container_width=True)
btn2.button("🔗 对比日自动取基准日前一成交日", on_click=sync_prev_to_trade_date, use_container_width=True)

today_cn = china_now().date()
col1, col2 = st.columns(2)
base_date = col1.date_input(
    "基准日期（默认最近成交日，可改任意日期）",
    key="base_date",
    max_value=today_cn,
)
prev_date = col2.date_input(
    "对比日期（默认上一成交日，可改任意日期）",
    key="prev_date",
    max_value=today_cn,
)

date_base = base_date.strftime("%Y-%m-%d")
date_prev = prev_date.strftime("%Y-%m-%d")

if st.button("计算差值排名与重点标记", type="primary"):
    with st.spinner("拉取基准日数据…"):
        df_base, logs_base = fetch_strength(date_base)
    with st.spinner("拉取对比日数据…"):
        df_prev, logs_prev = fetch_strength(date_prev)
    with st.spinner("计算5日区间强度…"):
        df_5d = fetch_5d_strength(date_base)

    if df_base.empty or df_prev.empty:
        st.error("数据拉取为空：已移除前缀过滤，请展开下方日志看 Count/errcode/ZSType 情况。")
        with st.expander("查看接口调试信息（排查为什么拉取为空）", expanded=True):
            st.write("基准日请求日志：")
            st.json(logs_base)
            st.write("对比日请求日志：")
            st.json(logs_prev)
        st.stop()

    df_base_sorted = df_base.drop_duplicates(subset=["code"]).sort_values("strength", ascending=False).copy()
    df_base_sorted["rank_today"] = range(1, len(df_base_sorted) + 1)

    prev_name_map = df_prev.drop_duplicates(subset=["code"]).set_index("code")["name"].to_dict()

    merged = pd.merge(
        df_base_sorted[["code", "name", "strength", "rank_today"]],
        df_prev[["code", "strength"]],
        on="code",
        how="outer",
        suffixes=("_base", "_prev"),
    )

    merged["name"] = merged["name"].fillna(merged["code"].map(prev_name_map)).fillna("")
    merged["strength_base"] = pd.to_numeric(merged["strength_base"], errors="coerce").fillna(0.0)
    merged["strength_prev"] = pd.to_numeric(merged["strength_prev"], errors="coerce").fillna(0.0)
    merged["rank_today"] = pd.to_numeric(merged["rank_today"], errors="coerce").fillna(999999)

    if not df_5d.empty:
        df_5d_sorted = df_5d.drop_duplicates(subset=["code"]).sort_values("strength_5d", ascending=False).copy()
        df_5d_sorted["rank_5d"] = range(1, len(df_5d_sorted) + 1)
        merged = pd.merge(
            merged,
            df_5d_sorted[["code", "strength_5d", "rank_5d"]],
            on="code",
            how="left",
        )
    else:
        merged["strength_5d"] = 0.0
        merged["rank_5d"] = 999999

    merged["strength_5d"] = pd.to_numeric(merged["strength_5d"], errors="coerce").fillna(0.0)
    merged["rank_5d"] = pd.to_numeric(merged["rank_5d"], errors="coerce").fillna(999999)

    merged["diff"] = merged["strength_base"] - merged["strength_prev"]

    cond1 = (merged["rank_today"] <= 8) & (merged["strength_base"] > 1500)
    cond2 = (merged["strength_5d"] > 5000) & (merged["rank_5d"] <= 10)
    cond3 = (merged["diff"] > 1000) & (merged["diff"] < 6500)
    merged["重点标记"] = cond1 & cond2 & cond3

    merged = merged.sort_values(by=["重点标记", "diff"], ascending=[False, False]).reset_index(drop=True)
    merged.index += 1

    display_cols = [
        "重点标记", "name", "code", "strength_base", "strength_prev",
        "diff", "rank_today", "strength_5d", "rank_5d"
    ]
    display_df = merged[display_cols].rename(columns={
        "name": "板块名称",
        "code": "板块代码",
        "strength_base": f"基准日强度({date_base})",
        "strength_prev": f"对比日强度({date_prev})",
        "diff": "强度差值(基准-对比)",
        "rank_today": "日内强度排名",
        "strength_5d": "5日区间强度",
        "rank_5d": "5日强度排名",
    })
    display_df["重点标记"] = display_df["重点标记"].map({True: "⭐ 重点", False: ""})

    focus_df = display_df[display_df["重点标记"] == "⭐ 重点"]
    st.subheader(f"⭐ 重点标记板块（共 {len(focus_df)} 个）")
    if not focus_df.empty:
        st.success(
            "命中条件：日内强度排名前8且>1500；5日区间强度>5000且排名前10；"
            "两日强度差在 1000~6500 之间。"
        )
        st.dataframe(focus_df, use_container_width=True)
    else:
        st.info("当前没有同时满足所有重点条件的板块。")

    st.subheader("全部板块差值排名（重点行已高亮）")

    def highlight_focus(row):
        if row["重点标记"] == "⭐ 重点":
            return ["background-color: #ffd6d6; color: #9b0000; font-weight: bold"] * len(row)
        return [""] * len(row)

    styled_df = (
        display_df.style
        .format({
            f"基准日强度({date_base})": "{:.0f}",
            f"对比日强度({date_prev})": "{:.0f}",
            "强度差值(基准-对比)": "{:.0f}",
            "5日区间强度": "{:.0f}",
            "日内强度排名": "{:.0f}",
            "5日强度排名": "{:.0f}",
        })
        .apply(highlight_focus, axis=1)
    )
    st.dataframe(styled_df, use_container_width=True)

    with st.expander("接口请求日志（正常时可忽略）"):
        st.json(logs_base[-5:] + logs_prev[-5:])

    st.caption(
        "差值 = 基准日强度 − 对比日强度；"
        "5日区间强度 = 基准日及前4个有效交易日强度累计值；"
        "当前版本已移除 8010–8018 前缀过滤。"
    )