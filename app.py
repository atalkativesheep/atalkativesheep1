import numpy as np
import pandas as pd
import requests
import streamlit as st
import time
import io
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from PIL import Image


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
THS_AUTHOR_URL = "https://t.10jqka.com.cn/494854872/"
THS_SHARE_URL = "https://t.10jqka.com.cn/m/post/postShareDetail/?pid={pid}"
THS_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/122.0 Safari/537.36",
    "Referer": "https://t.10jqka.com.cn/",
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
    """统计最近 lookback_days 个有效交易日内，每日日内强度前 top_n 的出现次数。 仅作参考统计，不参与重点板块/重点股票筛选。 """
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


# ==================== 同花顺热点复盘：官方每日《涨停复盘》长图分区 ====================
THS_CANONICAL_THEMES = {
    "AI安全": "AI安全/AI应用",
    "AI安全/AI应用": "AI安全/AI应用",
    "算力": "算力/半导体产业链",
    "算力/AI基建": "算力/半导体产业链",
    "算力/半导体产业链": "算力/半导体产业链",
    "半导体": "半导体/PCB",
    "半导体/PCB": "半导体/PCB",
    "电池": "锂电池",
    "锂电池": "锂电池",
    "小金属/稀土": "稀土",
    "稀土": "稀土",
    "量子科技": "量子科技/网络安全",
    "网络安全": "量子科技/网络安全",
    "量子科技/网络安全": "量子科技/网络安全",
    "房地产": "地产产业链",
    "小金属": "稀土",
}
THS_OCR_FIXES = {"据要素": "数据要素", "Al安全": "AI安全", "字头": "中字头"}
THS_IGNORE_SECTIONS = {"公告", "公告相关", "其他概念", "其他"}
THS_KNOWN_THEMES = {
    "机器人", "算力/半导体产业链", "大消费", "AI安全/AI应用", "化工",
    "光通信", "汽车产业链", "端侧AI", "半导体/PCB", "海南自贸区", "电力",
    "AI应用", "医药", "地产产业链", "并购重组", "核电", "量子科技/网络安全",
    "锂电池", "光伏", "军工", "名称炒作", "数据要素", "核聚变", "水产", "环保",
    "稀土", "造纸", "中字头",
}
_THS_OCR_ENGINE = None


def _ths_get_text(url, timeout=30, retries=4):
    last = None
    for attempt in range(retries):
        try:
            resp = requests.get(url, headers=THS_HEADERS, timeout=timeout)
            resp.raise_for_status()
            return resp.text
        except Exception as exc:
            last = exc
            time.sleep(0.8 * (attempt + 1))
    raise RuntimeError("同花顺复盘文章读取失败") from last


def _ths_review_date(month, day, base_date):
    """M-D title -> date; skip future posts, roll year near New Year."""
    for year in (base_date.year, base_date.year - 1):
        try:
            candidate = date(year, int(month), int(day))
        except ValueError:
            continue
        if candidate <= base_date and (year == base_date.year or base_date.month <= 2):
            return candidate
    return None


@st.cache_data(ttl=1800, show_spinner=False)
def _ths_review_posts(base_date_str, lookback_days=10):
    """Read the official data-visualization author feed and pick daily reviews."""
    base_date = datetime.strptime(base_date_str, "%Y-%m-%d").date()
    reviews = {}
    pages_read = 0
    oldest_seen = None
    for page in range(1, 26):
        text = _ths_get_text(f"{THS_AUTHOR_URL}?page={page}", timeout=30, retries=4)
        pages_read = page
        for li in re.findall(r'<li class="ucwlist-all[^>]*>(.*?)</li>', text, re.S):
            tm = re.search(
                r'ucwlist-fd-title fwb">\s*<a[^>]+href="([^"]+)"[^>]*>([^<]+)</a>', li
            )
            dm = re.search(r'ucwlist-fd-time[^>]*>([^<]+)</a>', li)
            if not tm:
                continue
            title = tm.group(2).strip()
            m = re.match(r"^(\d{1,2})月(\d{1,2})日涨停复盘[：:](.+)$", title)
            if not m:
                continue
            post_date = _ths_review_date(int(m.group(1)), int(m.group(2)), base_date)
            if post_date is None:
                continue
            ds = post_date.isoformat()
            pid_match = re.search(r"pid_(\d+)", tm.group(1))
            reviews.setdefault(ds, {
                "date": ds,
                "title": title,
                "url": tm.group(1),
                "pid": pid_match.group(1) if pid_match else "",
                "feed_date": dm.group(1).strip() if dm else "",
            })
            if oldest_seen is None or post_date < oldest_seen:
                oldest_seen = post_date
        if len(reviews) >= int(lookback_days):
            break
        if oldest_seen and (base_date - oldest_seen).days > 55:
            break
    ordered = sorted(reviews.values(), key=lambda x: x["date"])
    return ordered[-max(1, int(lookback_days)):], {
        "source": "同花顺数据可视化《涨停复盘》官方长图",
        "source_url": THS_AUTHOR_URL,
        "field_label": "同花顺官方《涨停复盘》栏目",
        "base_date": base_date_str,
        "pages_read": pages_read,
        "latest_date": ordered[-1]["date"] if ordered else None,
        "exact_date": bool(ordered and ordered[-1]["date"] == base_date_str),
        "complete": len(ordered) >= int(lookback_days),
    }


@st.cache_data(ttl=1800, show_spinner=False)
def _ths_review_image(pid):
    """Download the main long image of one official daily review post."""
    if not pid:
        return b""
    html = _ths_get_text(THS_SHARE_URL.format(pid=pid), timeout=30, retries=3)
    seg = re.search(r'post-text">(.*?)</div>', html, re.S)
    imgs = re.findall(r'<img[^>]+src="([^"]+)"', seg.group(1)) if seg else []
    if not imgs:
        return b""
    img_url = imgs[0]
    if img_url.startswith("//"):
        img_url = "https:" + img_url
    for attempt in range(3):
        try:
            resp = requests.get(img_url, headers=THS_HEADERS, timeout=90)
            resp.raise_for_status()
            return resp.content
        except Exception:
            time.sleep(1.0 * (attempt + 1))
    return b""


def _ths_heading_bands(arr):
    """Find the golden theme-header bars in the review image."""
    mask = (
        (arr[:, :, 0] > 230)
        & (arr[:, :, 1] > 200)
        & (arr[:, :, 1] < 245)
        & (arr[:, :, 2] < 190)
        & ((arr[:, :, 0].astype(int) - arr[:, :, 2].astype(int)) > 45)
    )
    rows = np.where(mask.mean(axis=1) > 0.35)[0]
    bands = []
    if len(rows) == 0:
        return bands
    start = prev = int(rows[0])
    for r in rows[1:]:
        r = int(r)
        if r == prev + 1:
            prev = r
            continue
        if prev - start >= 8:
            bands.append((start, prev))
        start = prev = r
    if prev - start >= 8:
        bands.append((start, prev))
    merged = []
    for start, end in bands:
        if merged and start - merged[-1][1] <= 4:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def _ths_norm_section(line):
    line = str(line).strip()
    if "：" not in line and ":" not in line:
        return None
    prefix = re.split("[：:]", line, 1)[0].strip()
    if not prefix or prefix in THS_IGNORE_SECTIONS:
        return None
    if prefix.startswith("总") or prefix.endswith(("个数", "模型", "率", "涨幅")):
        return None
    if re.search(r"\d", prefix):
        return None
    prefix = THS_OCR_FIXES.get(prefix, prefix).replace("Al", "AI")
    return THS_CANONICAL_THEMES.get(prefix, prefix)


def _ths_title_themes(title):
    m = re.search(r"涨停复盘[：:](.+)$", title)
    if not m:
        return []
    body = re.sub(r"等?领涨$", "", m.group(1).strip())
    themes = []
    for name in body.split("、"):
        name = name.strip().replace("Al", "AI")
        if name:
            themes.append(THS_CANONICAL_THEMES.get(name, name))
    return list(dict.fromkeys(themes))


def _ths_ocr_themes(image_bytes, title):
    """OCR only the golden header bars; fall back to post-title themes."""
    global _THS_OCR_ENGINE
    try:
        if not image_bytes:
            raise RuntimeError("empty image")
        from rapidocr_onnxruntime import RapidOCR

        if _THS_OCR_ENGINE is None:
            _THS_OCR_ENGINE = RapidOCR()
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        arr = np.array(img)
        h, w, _ = arr.shape
        themes = []
        for start, end in _ths_heading_bands(arr):
            crop = img.crop((
                max(0, int(w * 0.09)), max(0, start - 8),
                min(w, int(w * 0.91)), min(h, end + 10),
            ))
            crop_arr = np.array(crop)
            # The band is known to contain exactly one heading. Recognition-
            # only is far faster than running text detection on every bar.
            result, _ = _THS_OCR_ENGINE(
                crop_arr, use_det=False, use_cls=False, use_rec=True
            )
            text = "".join(str(x[0]) for x in (result or [])).strip()
            theme = _ths_norm_section(text)
            if theme is None or theme not in THS_KNOWN_THEMES:
                # Rare recognition-only miss (e.g. "环保：..." duplicated):
                # run full detection for this one heading only.
                full, _ = _THS_OCR_ENGINE(crop_arr)
                text = "".join(str(x[1]) for x in (full or [])).strip()
                theme = _ths_norm_section(text)
            if theme and theme not in themes:
                themes.append(theme)
        # The post title is the editor's official leading-theme summary. Use
        # it as a safety net if a long-image heading was missed by OCR.
        for theme in _ths_title_themes(title):
            if theme not in themes:
                themes.append(theme)
        if themes:
            return themes, True
    except Exception:
        pass
    return _ths_title_themes(title), False


def compute_ths_theme_stats(daily_df, dates, watch_appearances=2, mainline_streak=3):
    """10日出现次数、最长连续、当前连续、主线/适当关注标记。"""
    date_order = sorted({str(x) for x in dates})
    rows = []
    for theme_name, group in daily_df.groupby("theme_name", sort=False):
        present = set(group["date"].astype(str))
        flags = [d in present for d in date_order]
        max_streak = cur = 0
        for flag in flags:
            cur = cur + 1 if flag else 0
            max_streak = max(max_streak, cur)
        current_streak = 0
        for flag in reversed(flags):
            if not flag:
                break
            current_streak += 1
        count = len(present)
        is_mainline = max_streak >= int(mainline_streak)
        is_watch = (count == int(watch_appearances)) and not is_mainline
        rows.append({
            "代码": str(theme_name),
            "板块名称": str(theme_name),
            "近10日出现次数": int(count),
            "最长连续天数": int(max_streak),
            "当前连续天数": int(current_streak),
            "出现日期": "、".join(sorted(present)),
            "标记": "主线板块" if is_mainline else ("适当关注" if is_watch else "主题板块"),
            "is_mainline": bool(is_mainline),
            "is_watch": bool(is_watch),
        })
    if not rows:
        return pd.DataFrame(columns=[
            "代码", "板块名称", "近10日出现次数", "最长连续天数", "当前连续天数",
            "出现日期", "标记", "is_mainline", "is_watch",
        ])
    df = pd.DataFrame(rows)
    order = {"主线板块": 0, "适当关注": 1, "主题板块": 2}
    df["_order"] = df["标记"].map(order).fillna(9)
    return df.sort_values(
        ["_order", "近10日出现次数", "最长连续天数", "板块名称"],
        ascending=[True, False, False, True],
    ).drop(columns=["_order"]).reset_index(drop=True)


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_ths_hot_review(base_date_str, lookback_days=10, watch_appearances=2, mainline_streak=3):
    """Official daily review theme stats; full image sections via OCR."""
    posts, meta = _ths_review_posts(base_date_str, lookback_days=lookback_days)
    if not posts:
        raise RuntimeError("同花顺官方涨停复盘暂无可用的历史文章")
    rows = []
    ocr_dates = []
    fallback_dates = []
    for post in posts:
        themes, ocr_ok = _ths_ocr_themes(_ths_review_image(post["pid"]), post["title"])
        (ocr_dates if ocr_ok else fallback_dates).append(post["date"])
        for rank, theme_name in enumerate(themes, start=1):
            rows.append({
                "date": post["date"],
                "theme_name": str(theme_name),
                "rank_in_day": rank,
                "post_title": post["title"],
                "post_url": post["url"],
            })
    daily = pd.DataFrame(rows, columns=["date", "theme_name", "rank_in_day", "post_title", "post_url"])
    stats = compute_ths_theme_stats(
        daily, [p["date"] for p in posts],
        watch_appearances=int(watch_appearances),
        mainline_streak=int(mainline_streak),
    )
    meta.update({
        "lookback_days": int(lookback_days),
        "days_used": len(posts),
        "dates_used": [p["date"] for p in posts],
        "watch_appearances": int(watch_appearances),
        "mainline_streak": int(mainline_streak),
        "ocr_dates": sorted(ocr_dates),
        "title_fallback_dates": sorted(fallback_dates),
    })
    return stats, meta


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
st.caption("满足“原规则”“新增规则”“回落规则”任意一组即标为重点；三组互不要求同时满足。")
top_n = 10

c1, c2, c3, c4 = st.columns(4)
with c1:
    min_today = st.number_input("原规则：今日日内强度 >", value=1500, step=100)
with c2:
    min_5d = st.number_input("5日区间强度 >（原规则/新增规则共用）", value=5000, step=100)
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

h1, h2, h3, h4 = st.columns(4)
with h1:
    high_prev_min = st.number_input("回落规则：昨日强度 >", value=10000, step=500)
with h2:
    high_prev_today_min = st.number_input("回落规则：今日强度 >", value=3800, step=100)
with h3:
    high_prev_5d_min = st.number_input("回落规则：5日区间强度 >", value=20000, step=500)
with h4:
    high_prev_5d_top_n = st.number_input(
        "回落规则：5日排名 ≤", min_value=1, max_value=10, value=5, step=1
    )
st.caption("回落规则另要求：今日强度 < 昨日强度；今日日内排名 ≤ 10。")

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

# 回落规则：昨日强度 > 10000，今日强度 > 3800 且低于昨日，今日排名前10，
# 5日区间强度 > 20000 且5日排名前5。
rule_high_prev = (
    cond_rank
    & (df_t["昨日日内强度"] > high_prev_min)
    & (df_t["今日日内强度"] > high_prev_today_min)
    & (df_t["今日日内强度"] < df_t["昨日日内强度"])
    & (df_t["5日区间强度"] > high_prev_5d_min)
    & (df_t["5日排名"] <= high_prev_5d_top_n)
    & has_required
)

df_t["原规则通过"] = rule_primary.fillna(False).astype(bool)
df_t["新增规则通过"] = rule_alt.fillna(False).astype(bool)
df_t["回落规则通过"] = rule_high_prev.fillna(False).astype(bool)
df_t["重点关注"] = (
    df_t["原规则通过"] | df_t["新增规则通过"] | df_t["回落规则通过"]
)
df_t["命中规则"] = df_t.apply(
    lambda row: "+".join(
        label for key, label in [
            ("原规则通过", "原规则"),
            ("新增规则通过", "新增规则"),
            ("回落规则通过", "回落规则"),
        ] if bool(row[key])
    ),
    axis=1,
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
    "差值", "5日区间强度", "5日排名", "回落规则通过", "重点关注", "命中规则",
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

st.markdown("---")
st.subheader("⑥ 同花顺热点复盘（官方每日《涨停复盘》长图分区 · 近10日）")
st.caption(
    "独立于开盘啦重点板块的第二套热点视觉：直接读取同花顺数据可视化账号每日《涨停复盘》官方长图，"
    "识别图中全部主题分区（如AI安全/AI应用、机器人、大消费、光通信、地产产业链等），统计最近10个交易日。"
    "窗口内最长连续出现≥3日 = 主线板块（红）；出现恰好2次且未达主线 = 适当关注（黄）；其余出现过的栏目 = 普通主题板块。"
    "该统计不参与上方开盘啦重点板块和重点股票筛选。"
)
st.caption("首次打开需要下载并识别官方长图分区，通常约30-60秒；结果缓存30分钟，后续刷新较快。")
ths_c1, ths_c2 = st.columns(2)
with ths_c1:
    ths_watch_n = st.number_input(
        "适当关注：近10日出现次数 =", min_value=1, max_value=10, value=2, step=1,
        key="ths_watch_appearances",
    )
with ths_c2:
    ths_mainline_days = st.number_input(
        "主线板块：窗口内最长连续上榜 ≥", min_value=2, max_value=10, value=3, step=1,
        key="ths_mainline_streak",
    )
try:
    with st.spinner("正在统计近10日同花顺概念热榜..."):
        ths_df, ths_meta = fetch_ths_hot_review(
            base_date,
            lookback_days=10,
            watch_appearances=int(ths_watch_n),
            mainline_streak=int(ths_mainline_days),
        )
    if not ths_meta.get("exact_date", True):
        st.caption(f"提示：同花顺数据最新日期为 {ths_meta.get('latest_date', '未知')}，已按所选日期之前的数据统计。")
    if ths_df.empty:
        st.info("同花顺热点复盘暂无可用的主题数据。")
    else:
        ths_main = ths_df[ths_df["is_mainline"]].copy()
        ths_watch = ths_df[ths_df["is_watch"]].copy()
        tm1, tm2, tm3, tm4 = st.columns(4)
        tm1.metric("主题板块", len(ths_df))
        tm2.metric("主线板块", len(ths_main))
        tm3.metric("适当关注", len(ths_watch))
        tm4.metric("统计交易日", f"{ths_meta.get('days_used', 0)}/10")
        if not ths_main.empty:
            st.markdown(
                "**主线板块（着重标记）**："
                + "、".join(
                    f"{r['板块名称']}（最长连{int(r['最长连续天数'])}日/{int(r['近10日出现次数'])}次）"
                    for _, r in ths_main.sort_values(
                        ["最长连续天数", "近10日出现次数"], ascending=False
                    ).iterrows()
                )
            )
        else:
            st.info("当前10日窗口内没有连续3日及以上的主线板块。")
        if not ths_watch.empty:
            st.markdown(
                f"**适当关注（出现{int(ths_watch_n)}次）**：" + "、".join(ths_watch["板块名称"].tolist())
            )
        show_cols = [
            "标记", "板块名称", "近10日出现次数", "最长连续天数",
            "当前连续天数", "出现日期",
        ]
        ths_out = ths_df[show_cols].copy()

        def highlight_ths_row(row):
            if row["标记"] == "主线板块":
                return ["background-color: #FDE2E4; color: #B00020; font-weight: bold"] * len(row)
            if row["标记"] == "适当关注":
                return ["background-color: #FFF3BF; color: #5C4200; font-weight: bold"] * len(row)
            return [""] * len(row)

        ths_styled = ths_out.style.apply(highlight_ths_row, axis=1).format(
            na_rep="—",
        )
        st.dataframe(ths_styled, use_container_width=True, hide_index=True)
        st.download_button(
            "⬇️ 下载同花顺热点复盘CSV",
            ths_out.to_csv(index=False).encode("utf-8-sig"),
            f"同花顺热点复盘_{base_date}.csv",
            "text/csv",
            key="dl_ths_hot_review",
        )
except Exception as exc:
    st.warning(f"同花顺热点复盘统计暂不可用：{exc}")

st.caption(
    "数据来源：开盘啦 APP 板块强度/5日区间强度接口；同花顺数据可视化每日《涨停复盘》官方长图"
    "（OCR主题分区）。仅作盘中候选池筛选，不构成交易建议。"
    "企业微信里的开盘啦重点股票图和同花顺主题两张图片由本地 Python 系统生成并推送；"
    "本页面负责板块强度、重点标注、短期主题参考和同花顺热点复盘统计。"
)