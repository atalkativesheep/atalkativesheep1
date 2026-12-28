import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import date, timedelta

st.set_page_config(page_title="开盘啦概念强度筛选（API版）", layout="wide")
st.title("📊 开盘啦概念板块强度筛选器")
st.caption("今日前10由开盘啦API实时拉取，可手动修改；填入昨日强度与5日区间强度后自动高亮。")

# ============================================================
# 开盘啦 API 配置
# ============================================================
HEADERS = {
    "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 9; SHARK PRS-A0 Build/PQ3A.190605.01141736)",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Accept-Encoding": "gzip",
    "Connection": "Keep-Alive",
}

TODAY_URL = "https://apphwhq.longhuvip.com/w1/api/index.php"
HIS_URL = "https://apphis.longhuvip.com/w1/api/index.php"


@st.cache_data(ttl=300, show_spinner="正在从开盘啦拉取今日概念板块强度...")
def fetch_today_strength(page_size: int = 50, max_pages: int = 3):
    """
    拉取今日概念板块强度排名。
    参数顺序：a=RealRankingInfo, c=ZhiShuRanking, Type=1, ZSType=7
    """
    all_rows = []
    for idx in range(max_pages):
        payload = {
            "a": "RealRankingInfo",
            "c": "ZhiShuRanking",
            "Type": "1",
            "ZSType": "7",
            "Order": "1",
            "Index": str(idx * page_size),
            "st": str(page_size),
            "PhoneOSNew": "2",
        }
        try:
            resp = requests.post(TODAY_URL, headers=HEADERS, data=payload, timeout=15)
            data = resp.json()
        except Exception as e:
            st.warning(f"API第{idx+1}页请求失败：{str(e)[:100]}")
            break

        lst = data.get("list") or []
        if not lst:
            break

        for item in lst:
            # 字段映射：[0]代码, [1]名称, [2]强度
            if len(item) >= 3 and item[2] is not None:
                try:
                    strength = float(item[2])
                except (TypeError, ValueError):
                    continue
                all_rows.append({
                    "代码": str(item[0]) if item[0] else "",
                    "板块名称": str(item[1]) if item[1] else "",
                    "今日强度": strength,
                })

        if len(lst) < page_size:
            break

    if not all_rows:
        return pd.DataFrame(columns=["代码", "板块名称", "今日强度"])

    df = pd.DataFrame(all_rows)
    df = df.drop_duplicates(subset=["板块名称"]).reset_index(drop=True)
    # 按强度降序，取前10
    df = df.sort_values("今日强度", ascending=False).head(10).reset_index(drop=True)
    return df


# ============================================================
# 可选：尝试用历史接口聚合5日平均强度（默认不自动跑，避免慢启动）
# ============================================================
def fetch_historical_strength(date_str: str):
    """获取指定日期的板块强度（历史域名）。"""
    payload = {
        "a": "RealRankingInfo",
        "c": "ZhiShuRanking",
        "Date": date_str,
        "Type": "1",
        "ZSType": "7",
        "Order": "1",
        "Index": "0",
        "st": "50",
    }
    try:
        resp = requests.post(HIS_URL, headers=HEADERS, data=payload, timeout=15)
        data = resp.json()
        lst = data.get("list") or []
        rows = []
        for item in lst:
            if len(item) >= 3 and item[2] is not None:
                rows.append({
                    "板块名称": str(item[1]),
                    "强度": float(item[2]),
                })
        return pd.DataFrame(rows)
    except Exception:
        return pd.DataFrame()


# ============================================================
# 初始化今日表格（自动拉取 + 可编辑）
# ============================================================
if "today_df" not in st.session_state:
    df_today = fetch_today_strength()
    if df_today.empty:
        st.error("API未能拉取到数据，请检查网络或稍后重试；你也可以在下表手动粘贴前10。")
        df_today = pd.DataFrame({
            "代码": [""]*10,
            "板块名称": [""]*10,
            "今日强度": [None]*10,
        })
    else:
        st.success(f"已从开盘啦拉取今日概念板块强度前10（共 {len(df_today)} 条）。")
    # 补齐你要求的两列
    df_today["昨日强度"] = np.nan
    df_today["5日区间强度"] = np.nan
    st.session_state.today_df = df_today

st.subheader("① 今日概念板块强度前10（可自由增删改）")
st.info(
    "「今日强度」由API拉取，你可以在表格里直接改成APP里看到的数值。"
    "「昨日强度」填上一交易日对应板块的开盘啦日内强度。"
    "「5日区间强度」填开盘啦APP「多日统计→5日」的数值。"
)

edited = st.data_editor(
    st.session_state.today_df,
    num_rows="dynamic",
    use_container_width=True,
    key="editor_main",
    column_config={
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "今日强度": st.column_config.NumberColumn("今日强度（可改）", step=1),
        "昨日强度": st.column_config.NumberColumn("昨日强度（你来填）", step=1),
        "5日区间强度": st.column_config.NumberColumn("5日区间强度（你来填）", step=1),
    },
    hide_index=True,
)

df = edited.copy()
df["板块名称"] = df["板块名称"].astype(str).str.strip()
df = df[df["板块名称"].notna() & (df["板块名称"] != "") & (df["板块名称"] != "None")].copy()
for c in ["今日强度", "昨日强度", "5日区间强度"]:
    df[c] = pd.to_numeric(df[c], errors="coerce")

df_valid = df[df["今日强度"].notna()].copy()
if df_valid.empty:
    st.warning("请至少保留一行并填入今日强度。")
    st.stop()

# 自动按今日强度重算排名（保持前10口径）
df_valid["今日排名"] = df_valid["今日强度"].rank(ascending=False, method="min").astype(int)
df_valid["差值"] = df_valid["今日强度"] - df_valid["昨日强度"]

# ============================================================
# 筛选条件（按你的要求预置）
# ============================================================
st.subheader("② 筛选门槛（默认按你的要求，可调）")
c1, c2, c3, c4 = st.columns(4)
with c1:
    min_today = st.number_input("今日强度 >", value=1500, step=100)
with c2:
    min_5d = st.number_input("5日区间强度 >", value=5000, step=100)
with c3:
    min_diff = st.number_input("差值 >", value=550, step=50)
with c4:
    max_diff = st.number_input("差值 <", value=6500, step=100)

# 5日排名与“大于前10”门槛
has_5d = df_valid["5日区间强度"].notna()
df_valid["5日排名"] = np.nan
if has_5d.any():
    df_valid.loc[has_5d, "5日排名"] = (
        df_valid.loc[has_5d, "5日区间强度"].rank(ascending=False, method="min")
    )

five_vals = df_valid["5日区间强度"].dropna().sort_values(ascending=False)
# “大于前10”理解为：大于第10名的5日强度值（若不足10个，则门槛无法计算，该条件按False）
threshold_5d_10 = five_vals.iloc[9] if len(five_vals) >= 10 else np.nan

cond_today_rank = df_valid["今日排名"] <= 10
cond_today_val = df_valid["今日强度"] > min_today
cond_5d_val = df_valid["5日区间强度"] > min_5d
cond_5d_gt10 = (
    df_valid["5日区间强度"] > threshold_5d_10
    if pd.notna(threshold_5d_10)
    else pd.Series(False, index=df_valid.index)
)
cond_diff = (df_valid["差值"] > min_diff) & (df_valid["差值"] < max_diff)
cond_has = df_valid["昨日强度"].notna() & df_valid["5日区间强度"].notna()

df_valid["重点关注"] = (
    cond_today_rank & cond_today_val & cond_5d_val & cond_5d_gt10 & cond_diff & cond_has
)

# ============================================================
# 输出与高亮
# ============================================================
st.subheader("③ 结果（黄底加粗 = 全部条件满足）")
display_cols = ["今日排名", "代码", "板块名称", "今日强度", "5日区间强度", "5日排名", "昨日强度", "差值", "重点关注"]
out = df_valid[display_cols].sort_values("今日强度", ascending=False).reset_index(drop=True)

def highlight_row(row):
    if bool(row["重点关注"]):
        return ["background-color: #FFF3CD; color: #B00020; font-weight: bold"] * len(row)
    return [""] * len(row)

styled = out.style.apply(highlight_row, axis=1).format({
    "今日强度": "{:.0f}", "5日区间强度": "{:.0f}",
    "5日排名": "{:.0f}", "昨日强度": "{:.0f}", "差值": "{:+.0f}",
}, na_rep="—")
st.dataframe(styled, use_container_width=True, hide_index=True)

focus = out[out["重点关注"]]
if not focus.empty:
    st.success(f"✅ 满足全部条件：{len(focus)} 个板块")
    st.dataframe(focus, use_container_width=True, hide_index=True)
else:
    st.info("暂无同时满足所有条件的板块。请确认「昨日强度」和「5日区间强度」已填全。")

st.download_button(
    "⬇️ 下载结果CSV",
    out.to_csv(index=False).encode("utf-8-sig"),
    "开盘啦强度筛选结果.csv",
    "text/csv",
)