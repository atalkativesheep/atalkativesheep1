# app.py
import streamlit as st
import requests
import pandas as pd
from datetime import datetime, timedelta, timezone

# 备用域名列表（优先使用今日/实时域名，失败后自动切换）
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


def china_now():
    return datetime.now(timezone(timedelta(hours=8)))


def china_today_str():
    return china_now().strftime("%Y-%m-%d")


def _parse_rows(all_rows, date_str):
    if not all_rows:
        return pd.DataFrame(columns=["code", "name", "strength", "date"])

    # 兼容每行长度不完全一致的情况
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
    debug_logs 记录每次请求的域名、状态码、响应片段，方便排查拉取失败原因
    """
    urls = DOMAINS_TODAY if date_str == china_today_str() else DOMAINS_HIST
    debug_logs = []
    all_rows = []

    for url in urls:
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
                "ZSType": "7",
                "Index": str(index),
                "st": str(page_size),
                "apiv": "w42",          # 关键版本参数
                "PhoneOSNew": "1",
            }
            try:
                r = requests.post(
                    url,
                    data=payload,
                    headers=COMMON_HEADERS,
                    timeout=15,
                )
                text_preview = (r.text or "")[:300]
                debug_logs.append({
                    "url": url,
                    "date": date_str,
                    "index": index,
                    "status": r.status_code,
                    "resp_preview": text_preview,
                })
                r.raise_for_status()
                data = r.json()
            except Exception as e:
                debug_logs.append({
                    "url": url,
                    "date": date_str,
                    "index": index,
                    "status": "EXCEPTION",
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

        # 如果当前域名成功拿到数据，就不再换下一个域名
        if all_rows and not url_failed:
            break

    if not all_rows:
        return pd.DataFrame(columns=["code", "name", "strength", "date"]), debug_logs

    # 只保留概念板块（8010–8018开头），过滤为空则保留全部兜底
    concept_prefixes = tuple("8010 8011 8012 8013 8014 8015 8016 8017 8018".split())
    concept_rows = [r for r in all_rows if len(r) > 0 and str(r[0]).startswith(concept_prefixes)]
    if not concept_rows:
        concept_rows = all_rows

    return _parse_rows(concept_rows, date_str), debug_logs


@st.cache_data(ttl=300, show_spinner=False)
def fetch_5d_strength(base_date_str: str):
    """从基准日往前取 5 个有效交易日，累计日内强度作为 5 日区间强度"""
    days = []
    cur = datetime.strptime(base_date_str, "%Y-%m-%d").date()

    for _ in range(20):  # 最多回溯 20 个自然日，跳过周末/节假日
        d_str = cur.strftime("%Y-%m-%d")
        df, _ = fetch_strength(d_str)
        if not df.empty:
            days.append(df)
            if len(days) >= 5:
                break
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
st.title("开盘啦概念板块 · 任意日期强度差值 & 重点标记")

today_cn = china_now().date()
col1, col2 = st.columns(2)
base_date = col1.date_input("基准日期（默认今日，可改任意日期）", value=today_cn)
prev_date = col2.date_input("对比日期（默认昨日，可改任意日期）", value=today_cn - timedelta(days=1))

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
        st.error("数据拉取为空：请检查所选日期是否为交易日、接口是否返回错误，下面展开查看调试信息。")
        with st.expander("查看接口调试信息（排查为什么拉取为空）", expanded=True):
            st.write("基准日请求日志：")
            st.json(logs_base)
            st.write("对比日请求日志：")
            st.json(logs_prev)
            st.info(
                "常见原因：1) 选到了周末/节假日；2) Streamlit Cloud 海外 IP 被开盘啦限流；"
                "3) 接口参数/版本已更新。若状态码为 403/502/超时，多为网络或 IP 限制。"
            )
        st.stop()

    # 基准日日内强度排名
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

    # 合并 5 日区间强度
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

    # 重点条件：
    # 1) 日内强度排名 <= 8 且 基准日强度 > 1500
    # 2) 5日区间强度 > 5000 且 5日排名 <= 10
    # 3) 强度差 > 1000 且 < 6500
    cond1 = (merged["rank_today"] <= 8) & (merged["strength_base"] > 1500)
    cond2 = (merged["strength_5d"] > 5000) & (merged["rank_5d"] <= 10)
    cond3 = (merged["diff"] > 1000) & (merged["diff"] < 6500)
    merged["重点标记"] = cond1 & cond2 & cond3

    # 重点优先，其次差值降序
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

    st.subheader("全部概念板块差值排名（重点行已高亮）")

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
        st.json(logs_base[-3:] + logs_prev[-3:])

    st.caption(
        "差值 = 基准日日内强度 − 对比日日内强度；"
        "5日区间强度 = 基准日及前4个有效交易日日内强度累计值。"
    )