import streamlit as st
import pandas as pd
import numpy as np

st.set_page_config(page_title="开盘啦板块强度筛选", layout="wide")
st.title("📊 开盘啦概念板块强度筛选器")
st.caption("流程：今日前10 → 填5日区间强度 → 填昨日强度 → 自动算差值并高亮")

# ---------- 默认预置你截图里的12-28前8名 ----------
DEFAULT_TODAY = [
    {"排名": 1, "代码": "801159", "板块名称": "机器人概念", "今日强度": 5011, "5日区间强度": None, "昨日日内强度": None},
    {"排名": 2, "代码": "801314", "板块名称": "ST板块",   "今日强度": 3708, "5日区间强度": None, "昨日日内强度": None},
    {"排名": 3, "代码": "803041", "板块名称": "光通信",   "今日强度": 3140, "5日区间强度": None, "昨日日内强度": None},
    {"排名": 4, "代码": "803018", "板块名称": "光纤概念", "今日强度": 3031, "5日区间强度": None, "昨日日内强度": None},
    {"排名": 5, "代码": "801511", "板块名称": "新型工业化", "今日强度": 2963, "5日区间强度": None, "昨日日内强度": None},
    {"排名": 6, "代码": "801584", "板块名称": "数字经济", "今日强度": 2594, "5日区间强度": None, "昨日日内强度": None},
    {"排名": 7, "代码": "801216", "板块名称": "PCB概念",  "今日强度": 1661, "5日区间强度": None, "昨日日内强度": None},
    {"排名": 8, "代码": "801074", "板块名称": "核电",     "今日强度": 1621, "5日区间强度": None, "昨日日内强度": None},
    {"排名": 9, "代码": "",       "板块名称": "待补第9名", "今日强度": None, "5日区间强度": None, "昨日日内强度": None},
    {"排名": 10,"代码": "",       "板块名称": "待补第10名","今日强度": None, "5日区间强度": None, "昨日日内强度": None},
]

if "base_df" not in st.session_state:
    st.session_state.base_df = pd.DataFrame(DEFAULT_TODAY)

st.subheader("① 今日前10 + 5日区间强度（可直接在表格里改/补第9、10名）")
st.info("5日区间强度请在开盘啦右上角点「多日统计」切5日后填入；不填的行不会通过5日条件。")

edited = st.data_editor(
    st.session_state.base_df,
    num_rows="dynamic",
    use_container_width=True,
    key="editor_today",
    column_config={
        "排名": st.column_config.NumberColumn("今日排名", min_value=1, max_value=20, step=1),
        "代码": st.column_config.TextColumn("代码"),
        "板块名称": st.column_config.TextColumn("板块名称"),
        "今日强度": st.column_config.NumberColumn("今日强度", step=1),
        "5日区间强度": st.column_config.NumberColumn("5日区间强度", step=1),
        "昨日日内强度": st.column_config.NumberColumn("昨日日内强度（你来填）", step=1),
    },
    hide_index=True,
)

# 清洗空行
df = edited.copy()
df["板块名称"] = df["板块名称"].astype(str).str.strip()
df = df[df["板块名称"].notna() & (df["板块名称"] != "") & (df["板块名称"] != "None")].copy()

for col in ["排名", "今日强度", "5日区间强度", "昨日日内强度"]:
    df[col] = pd.to_numeric(df[col], errors="coerce")

# 今日有效数据
df_valid = df[df["今日强度"].notna()].copy()

if df_valid.empty:
    st.warning("请先填今日强度。")
    st.stop()

# 自动按今日强度重算排名（若你不想自动算，可改成用你填的“排名”）
df_valid["今日排名"] = df_valid["今日强度"].rank(ascending=False, method="min").astype(int)

# 5日排名（只对填了5日强度的行排）
has_5d = df_valid["5日区间强度"].notna()
df_valid["5日排名"] = np.nan
if has_5d.any():
    df_valid.loc[has_5d, "5日排名"] = (
        df_valid.loc[has_5d, "5日区间强度"].rank(ascending=False, method="min")
    )

# 第10名5日门槛（若至少10个有5日值）
five_vals = df_valid["5日区间强度"].dropna().sort_values(ascending=False)
threshold_5d_10 = five_vals.iloc[9] if len(five_vals) >= 10 else np.nan

# 计算差值
df_valid["差值"] = df_valid["今日强度"] - df_valid["昨日日内强度"]

# ---------- 筛选条件参数 ----------
st.subheader("② 筛选门槛（默认按你的要求）")
c1, c2, c3, c4 = st.columns(4)
with c1:
    min_today = st.number_input("今日强度 >", value=1500, step=100)
with c2:
    min_5d = st.number_input("5日区间强度 >", value=5000, step=100)
with c3:
    min_diff = st.number_input("差值 >", value=550, step=50)
with c4:
    max_diff = st.number_input("差值 <", value=6500, step=100)

mode_5d = st.selectbox(
    "“5日区间强度大于5000且大于前10”的口径选择",
    [
        "5日区间强度>5000 且 5日排名<=10",
        "5日区间强度>5000 且 大于第10名5日强度值",
        "5日区间强度>5000（仅阈值，不额外卡5日排名）",
    ],
)

# 条件计算
cond_today_rank = df_valid["今日排名"] <= 10
cond_today_val = df_valid["今日强度"] > min_today
cond_5d_val = df_valid["5日区间强度"] > min_5d

if mode_5d == "5日区间强度>5000 且 5日排名<=10":
    cond_5d_rank = df_valid["5日排名"] <= 10
elif mode_5d == "5日区间强度>5000 且 大于第10名5日强度值":
    if pd.isna(threshold_5d_10):
        st.warning("当前填了5日强度的板块不足10个，无法计算“第10名5日强度”，该条件暂按False处理。")
        cond_5d_rank = pd.Series(False, index=df_valid.index)
    else:
        cond_5d_rank = df_valid["5日区间强度"] > threshold_5d_10
else:
    cond_5d_rank = pd.Series(True, index=df_valid.index)

cond_diff = (df_valid["差值"] > min_diff) & (df_valid["差值"] < max_diff)
cond_has_yesterday = df_valid["昨日日内强度"].notna()

df_valid["重点关注"] = (
    cond_today_rank & cond_today_val & cond_5d_val & cond_5d_rank & cond_diff & cond_has_yesterday
)

# ---------- 输出表格与高亮 ----------
st.subheader("③ 计算结果（黄底加粗=全部条件满足）")

display_cols = ["今日排名", "代码", "板块名称", "今日强度", "5日区间强度", "5日排名", "昨日日内强度", "差值", "重点关注"]
out = df_valid[display_cols].sort_values("今日强度", ascending=False).reset_index(drop=True)

def highlight_row(row):
    if bool(row["重点关注"]):
        return ["background-color: #FFF3CD; color: #B00020; font-weight: bold"] * len(row)
    return [""] * len(row)

styled = out.style.apply(highlight_row, axis=1).format({
    "今日强度": "{:.0f}",
    "5日区间强度": "{:.0f}",
    "5日排名": "{:.0f}",
    "昨日日内强度": "{:.0f}",
    "差值": "{:+.0f}",
}, na_rep="—")

st.dataframe(styled, use_container_width=True, hide_index=True)

focus = out[out["重点关注"]]
if not focus.empty:
    st.success(f"满足全部条件的有 {len(focus)} 个板块：")
    st.dataframe(focus, use_container_width=True, hide_index=True)
else:
    st.info("当前没有板块同时满足所有条件（记得把昨日强度和5日强度填全）。")

# 下载
csv = out.to_csv(index=False).encode("utf-8-sig")
st.download_button("下载结果CSV", csv, "板块强度筛选结果.csv", "text/csv")