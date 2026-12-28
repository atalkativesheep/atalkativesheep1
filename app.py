import streamlit as st
import pandas as pd
import numpy as np

st.set_page_config(page_title="板块强度筛选器", layout="wide")
st.title("📊 板块概念强度筛选器")

# ---------- 1. 数据录入 ----------
st.subheader("① 录入数据")
with st.expander("今日板块强度（Top 10）", expanded=True):
    today_text = st.text_area(
        "每行格式：板块名称,强度值",
        height=200,
        key="today",
        placeholder="人工智能,1800\n新能源,1600\n..."
    )

with st.expander("昨日板块强度（Top 10）"):
    yesterday_text = st.text_area(
        "每行格式：板块名称,强度值",
        height=200,
        key="yesterday",
        placeholder="人工智能,1300\n新能源,1500\n..."
    )

def parse_text(text):
    rows = []
    for line in text.strip().split("\n"):
        if not line.strip():
            continue
        parts = line.replace("，", ",").split(",")
        if len(parts) >= 2:
            name = parts[0].strip()
            try:
                val = float(parts[1].strip())
                rows.append({"板块": name, "强度": val})
            except:
                pass
    return pd.DataFrame(rows)

df_today = parse_text(today_text)
df_yesterday = parse_text(yesterday_text)

if df_today.empty:
    st.info("请先录入今日板块强度数据。")
    st.stop()

# ---------- 2. 计算差值 ----------
df_today["今日排名"] = df_today["强度"].rank(ascending=False, method="min").astype(int)
df_yesterday["昨日强度"] = df_yesterday["强度"] if not df_yesterday.empty else np.nan

merged = df_today.merge(
    df_yesterday[["板块", "强度"]].rename(columns={"强度": "昨日强度"}),
    on="板块", how="left"
)
merged["差值"] = merged["强度"] - merged["昨日强度"]
merged = merged.sort_values("强度", ascending=False).reset_index(drop=True)

# ---------- 3. 多条件筛选 ----------
st.subheader("② 筛选条件（可调节）")
col1, col2, col3 = st.columns(3)
with col1:
    min_today = st.number_input("今日强度 >", value=1500.0, step=100.0)
with col2:
    min_diff = st.number_input("差值 >", value=550.0, step=50.0)
with col3:
    max_diff = st.number_input("差值 <", value=6500.0, step=100.0)

# 5日区间强度：如果数据中有该列则使用，否则提示手动补充
if "5日强度" not in merged.columns:
    st.caption("⚠️ 当前数据未包含「5日区间强度」，筛选时将忽略该条件。如需启用，请在录入时增加一列。")

# 条件组合
cond_today = merged["强度"] > min_today
cond_diff = (merged["差值"] > min_diff) & (merged["差值"] < max_diff)
cond_rank = merged["今日排名"] <= 10  # 今日 Top 10

# 5日条件（如果存在）
if "5日强度" in merged.columns:
    cond_5d = merged["5日强度"] > 5000
else:
    cond_5d = pd.Series([True] * len(merged))

merged["重点关注"] = cond_today & cond_diff & cond_rank & cond_5d

# ---------- 4. 高亮样式 ----------
def highlight_row(row):
    if row["重点关注"]:
        return ["background-color: #FFF3CD; font-weight: bold"] * len(row)
    return [""] * len(row)

styled = merged.style.apply(highlight_row, axis=1).format(
    {"强度": "{:.0f}", "昨日强度": "{:.0f}", "差值": "{:+.0f}"},
    na_rep="—"
)

st.subheader("③ 结果表格（高亮行为「重点关注」）")
st.dataframe(styled, use_container_width=True, hide_index=True)

# ---------- 5. 重点关注清单 ----------
focus = merged[merged["重点关注"]]
if not focus.empty:
    st.subheader("✅ 重点关注板块")
    st.success(f"共 {len(focus)} 个板块满足全部条件：")
    st.dataframe(
        focus[["板块", "强度", "今日排名", "差值"]],
        use_container_width=True,
        hide_index=True
    )
else:
    st.info("当前没有板块同时满足所有筛选条件。")