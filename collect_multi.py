# -*- coding: utf-8 -*-
"""多平台榜单采集器：起点中文网 / 七猫中文网 / 热搜（抖音·百度·头条）。

数据来源（均为公开页面/公开接口，无需登录）：
  起点：https://m.qidian.com/rank/{board}/  与 https://m.qidian.com/sanjiang/
  七猫：https://www.qimao.com/paihang/{boy|girl}/{hot|new|over|collect|update}/{date|month}/
  热搜：抖音 iesdouyin hotsearch、百度热搜榜、今日头条热榜

写入同一 SQLite（FANQIE_DB）的 qd_snapshots / qm_snapshots / hot_snapshots 三张表。
每天运行一次即可，stat_date 取采集当天（北京时间）。

用法：
    python collect_multi.py
    python collect_multi.py --only qidian
    python collect_multi.py --only qimao
    python collect_multi.py --only hot
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("FANQIE_DB") or os.path.join(ROOT, "data", "fanqie.db")

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
HEADERS = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"}
SLEEP = 0.8

QD_BOARDS = [
    ("yuepiao", "月票榜"),
    ("hotsales", "畅销榜"),
    ("readindex", "阅读榜"),
    ("rec", "推荐榜"),
    ("newbook", "新书榜"),
    ("update", "更新榜"),
    ("sign", "签约榜"),
    ("newfans", "书友榜"),
    ("newauthor", "新人榜"),
]
QM_TYPES = [("hot", "大热榜"), ("new", "新书榜"), ("over", "完结榜"), ("collect", "收藏榜"), ("update", "更新榜")]
QM_PERIODS = [("date", "日榜"), ("month", "月榜")]
QM_CHANNELS = [("boy", "男生"), ("girl", "女生")]


def now_cn() -> str:
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")


def today_cn() -> str:
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")


def http_get(url: str, timeout: int = 20, referer: str | None = None, retry: int = 2) -> str:
    last = None
    for i in range(retry + 1):
        try:
            h = dict(HEADERS)
            if referer:
                h["Referer"] = referer
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding", "").lower() == "gzip" or raw[:2] == b"\x1f\x8b":
                    raw = gzip.decompress(raw)
                return raw.decode("utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001
            last = e
            if i < retry:
                time.sleep(1.5 + i * 2)
    raise RuntimeError(f"请求失败 {url}: {last}")


def strip_tags(s: str) -> str:
    s = re.sub(r"<br\s*/?>", " ", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'")
    return re.sub(r"\s+", " ", s).strip()


def parse_count(text: str):
    """'5.8万月票' -> 58000；'110.4 万 热度' -> 1104000；'1234' -> 1234；解析失败返回 None"""
    if not text:
        return None
    m = re.search(r"([\d.]+)\s*(亿|万)?", text.replace(",", ""))
    if not m:
        return None
    try:
        v = float(m.group(1))
    except ValueError:
        return None
    unit = m.group(2)
    if unit == "亿":
        v *= 1e8
    elif unit == "万":
        v *= 1e4
    return int(round(v))


def parse_word_number(text: str) -> int:
    """'76.14万字' -> 761400；'951.39万字' -> 9513900"""
    if not text:
        return 0
    m = re.search(r"([\d.]+)\s*(亿|万)?\s*字", text)
    if not m:
        return 0
    try:
        v = float(m.group(1))
    except ValueError:
        return 0
    unit = m.group(2)
    if unit == "亿":
        v *= 1e8
    elif unit == "万":
        v *= 1e4
    return int(round(v))


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS qd_snapshots (
            stat_date TEXT NOT NULL,
            board TEXT NOT NULL,
            channel TEXT NOT NULL DEFAULT 'male',
            rank_pos INTEGER,
            book_id TEXT NOT NULL,
            title TEXT,
            author TEXT,
            category TEXT,
            word_number INTEGER,
            score_text TEXT,
            score_value INTEGER,
            abstract TEXT,
            cover TEXT,
            url TEXT,
            extra TEXT,
            PRIMARY KEY (stat_date, board, channel, book_id)
        );
        CREATE TABLE IF NOT EXISTS qm_snapshots (
            stat_date TEXT NOT NULL,
            board TEXT NOT NULL,
            period TEXT NOT NULL,
            channel TEXT NOT NULL,
            rank_pos INTEGER,
            book_id TEXT NOT NULL,
            title TEXT,
            author TEXT,
            category TEXT,
            sub_category TEXT,
            status TEXT,
            word_number INTEGER,
            heat_text TEXT,
            heat_value INTEGER,
            abstract TEXT,
            cover TEXT,
            url TEXT,
            extra TEXT,
            PRIMARY KEY (stat_date, board, period, channel, book_id)
        );
        CREATE TABLE IF NOT EXISTS hot_snapshots (
            stat_date TEXT NOT NULL,
            platform TEXT NOT NULL,
            rank_pos INTEGER,
            title TEXT NOT NULL,
            hot_value INTEGER,
            label TEXT,
            url TEXT,
            extra TEXT,
            PRIMARY KEY (stat_date, platform, title)
        );
        """
    )


# ============================ 起点 ============================
def parse_qidian_rank(html: str, board: str) -> list[dict]:
    items = re.split(r'<div class="y-list__item"', html)[1:]
    out = []
    for idx, it in enumerate(items, 1):
        m = re.search(r'href="(?:https?:)?//m\.qidian\.com/book/(\d+)/"', it)
        if not m:
            continue
        book_id = m.group(1)
        tm = re.search(r'<h2[^>]*class="_title_[^"]*"[^>]*>(.*?)</h2>', it, re.S)
        title = strip_tags(tm.group(1)) if tm else ""
        if not title:
            continue
        sm = re.search(r'class="_bookTitleR_[^"]*"[^>]*>(.*?)</div>', it, re.S)
        score_text = strip_tags(sm.group(1)) if sm else ""
        dm = re.search(r'class="_bookDesc_[^"]*"[^>]*>(.*?)</p>', it, re.S)
        abstract = strip_tags(dm.group(1)) if dm else ""
        subm = re.search(r'class="_subTitle_[^"]*"[^>]*>(.*?)</p>', it, re.S)
        sub = strip_tags(subm.group(1)) if subm else ""
        parts = [p.strip() for p in sub.split("·")] if sub else []
        author = parts[0] if len(parts) > 0 else ""
        category = parts[1] if len(parts) > 1 else ""
        word_number = parse_word_number(sub)
        cm = re.search(r'data-src="(?:https?:)?(//bookcover\.yuewen\.com/[^"]+)"', it)
        cover = ("https:" + cm.group(1)) if cm else ""
        out.append(
            {
                "rank_pos": idx, "book_id": book_id, "title": title, "author": author, "category": category,
                "word_number": word_number, "score_text": score_text,
                "score_value": parse_count(score_text) if score_text else None,
                "abstract": abstract[:400], "cover": cover, "url": f"https://www.qidian.com/book/{book_id}/",
                "extra": "",
            }
        )
    return out


def parse_qidian_sanjiang(html: str) -> list[dict]:
    items = re.split(r'<div class="y-list__item"', html)[1:]
    out = []
    for idx, it in enumerate(items, 1):
        m = re.search(r'href="(?:https?:)?//m\.qidian\.com/book/(\d+)/"', it)
        if not m:
            continue
        book_id = m.group(1)
        tm = re.search(r'class="_bookTitle_[^"]*"[^>]*>(.*?)</h2>', it, re.S)
        title = strip_tags(tm.group(1)) if tm else ""
        if not title:
            continue
        pm = re.search(r'class="_time_[^"]*"[^>]*>(.*?)</p>', it, re.S)
        period = strip_tags(pm.group(1)) if pm else ""
        am = re.search(r'class="_bookTip_[^"]*"[^>]*>(.*?)</p>', it, re.S)
        author = strip_tags(am.group(1)) if am else ""
        tags = [strip_tags(x) for x in re.findall(r'<p><span>(.*?)</span></p>', it)]
        category = tags[0] if len(tags) > 0 else ""
        status = tags[1] if len(tags) > 1 else ""
        word_number = parse_word_number(" ".join(tags))
        dm = re.search(r'class="_bookDesc_[^"]*"[^>]*>(.*?)</p>', it, re.S)
        abstract = strip_tags(dm.group(1)) if dm else ""
        if not abstract:
            sm = re.search(r'class="_bookSubTitle_[^"]*"[^>]*>(.*?)</p>', it, re.S)
            abstract = strip_tags(sm.group(1)) if sm else ""
        cm = re.search(r'data-src="(?:https?:)?(//bookcover\.yuewen\.com/[^"]+)"', it)
        cover = ("https:" + cm.group(1)) if cm else ""
        out.append(
            {
                "rank_pos": idx, "book_id": book_id, "title": title, "author": author,
                "category": (category + ("·" + status if status else "")).strip("·"),
                "word_number": word_number, "score_text": period, "score_value": None,
                "abstract": abstract[:400], "cover": cover, "url": f"https://www.qidian.com/book/{book_id}/",
                "extra": period,
            }
        )
    return out


def collect_qidian(conn: sqlite3.Connection, stat_date: str) -> None:
    ok = fail = 0
    for board, name in QD_BOARDS:
        try:
            html = http_get(f"https://m.qidian.com/rank/{board}/")
            rows = parse_qidian_rank(html, board)
            for r in rows:
                conn.execute(
                    """INSERT OR REPLACE INTO qd_snapshots(stat_date,board,channel,rank_pos,book_id,title,author,category,
                       word_number,score_text,score_value,abstract,cover,url,extra) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (stat_date, board, "male", r["rank_pos"], r["book_id"], r["title"], r["author"], r["category"],
                     r["word_number"], r["score_text"], r["score_value"], r["abstract"], r["cover"], r["url"], r["extra"]),
                )
            conn.commit()
            ok += 1
            print(f"[qidian] {name}({board}): {len(rows)} 本")
        except Exception as e:  # noqa: BLE001
            fail += 1
            print(f"[qidian] {name}({board}): 失败 {str(e)[:100]}")
        time.sleep(SLEEP)
    # 三江推荐
    try:
        html = http_get("https://m.qidian.com/sanjiang/")
        rows = parse_qidian_sanjiang(html)
        for r in rows:
            conn.execute(
                """INSERT OR REPLACE INTO qd_snapshots(stat_date,board,channel,rank_pos,book_id,title,author,category,
                   word_number,score_text,score_value,abstract,cover,url,extra) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (stat_date, "sanjiang", "male", r["rank_pos"], r["book_id"], r["title"], r["author"], r["category"],
                 r["word_number"], r["score_text"], None, r["abstract"], r["cover"], r["url"], r["extra"]),
            )
        conn.commit()
        ok += 1
        period = rows[0]["extra"] if rows else ""
        print(f"[qidian] 三江推荐(sanjiang): {len(rows)} 本 {period}")
    except Exception as e:  # noqa: BLE001
        fail += 1
        print(f"[qidian] 三江推荐: 失败 {str(e)[:100]}")
    print(f"[qidian] 完成 {ok} 成功 / {fail} 失败")


# ============================ 七猫 ============================
def parse_qimao(html: str) -> list[dict]:
    items = re.split(r'<li class="rank-list-item"', html)[1:]
    out = []
    for idx, it in enumerate(items, 1):
        m = re.search(r'href="(https?://www\.qimao\.com/shuku/(\d+)/)"', it)
        if not m:
            continue
        url, book_id = m.group(1), m.group(2)
        tm = re.search(r'class="s-book-title"[^>]*>(.*?)</a>', it, re.S)
        title = strip_tags(tm.group(1)) if tm else ""
        if not title:
            continue
        info = re.search(r'<span class="s-book-info[^"]*"[^>]*>(.*?)</span>', it, re.S)
        info_html = info.group(1) if info else ""
        author_m = re.search(r'<a[^>]*>(.*?)</a>', info_html, re.S)
        author = strip_tags(author_m.group(1)) if author_m else ""
        cat_links = re.findall(r'<a[^>]*>(.*?)</a>', info_html, re.S)
        cats = [strip_tags(c) for c in cat_links[1:]] if len(cat_links) > 1 else []
        ems = [strip_tags(x) for x in re.findall(r"<em[^>]*>(.*?)</em>", info_html, re.S)]
        ems = [e for e in ems if e]
        status = ems[0] if len(ems) > 0 else ""
        word_number = parse_word_number(" ".join(ems))
        im = re.search(r'class="s-book-intro"[^>]*>(.*?)</span>', it, re.S)
        abstract = strip_tags(im.group(1)) if im else ""
        hm = re.search(r'class="rank-num"[^>]*>([\d.]+)</em>\s*<em class="rank-unit"[^>]*>(.*?)</em>\s*<em[^>]*>(.*?)</em>', it, re.S)
        heat_text, heat_value = "", None
        if hm:
            unit = strip_tags(hm.group(2))
            kind = strip_tags(hm.group(3))
            heat_text = f"{hm.group(1)} {unit} {kind}".strip()
            heat_value = parse_count(hm.group(1) + unit)
        cm = re.search(r'<img[^>]+src="([^"]+)"', it)
        cover = cm.group(1) if cm else ""
        out.append(
            {
                "rank_pos": idx, "book_id": book_id, "title": title, "author": author,
                "category": cats[0] if len(cats) > 0 else "", "sub_category": cats[1] if len(cats) > 1 else "",
                "status": status, "word_number": word_number, "heat_text": heat_text, "heat_value": heat_value,
                "abstract": abstract[:400], "cover": cover, "url": url,
            }
        )
    return out


def collect_qimao(conn: sqlite3.Connection, stat_date: str) -> None:
    ok = fail = 0
    for ch, ch_name in QM_CHANNELS:
        for typ, typ_name in QM_TYPES:
            for period, period_name in QM_PERIODS:
                url = f"https://www.qimao.com/paihang/{ch}/{typ}/{period}/"
                try:
                    html = http_get(url, referer="https://www.qimao.com/paihang/")
                    rows = parse_qimao(html)
                    for r in rows:
                        conn.execute(
                            """INSERT OR REPLACE INTO qm_snapshots(stat_date,board,period,channel,rank_pos,book_id,title,author,
                               category,sub_category,status,word_number,heat_text,heat_value,abstract,cover,url,extra)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (stat_date, typ, period, ch, r["rank_pos"], r["book_id"], r["title"], r["author"],
                             r["category"], r["sub_category"], r["status"], r["word_number"], r["heat_text"],
                             r["heat_value"], r["abstract"], r["cover"], r["url"], ""),
                        )
                    conn.commit()
                    ok += 1
                    if rows:
                        print(f"[qimao] {ch_name}·{typ_name}·{period_name}: {len(rows)} 本")
                    else:
                        print(f"[qimao] {ch_name}·{typ_name}·{period_name}: 0 本（页面结构可能变化）")
                except Exception as e:  # noqa: BLE001
                    fail += 1
                    print(f"[qimao] {ch_name}·{typ_name}·{period_name}: 失败 {str(e)[:90]}")
                time.sleep(SLEEP * 0.6)
    print(f"[qimao] 完成 {ok} 成功 / {fail} 失败")


# ============================ 热搜 ============================
def collect_douyin(conn: sqlite3.Connection, stat_date: str) -> int:
    url = "https://www.iesdouyin.com/web/api/v2/hotsearch/billboard/word/"
    data = json.loads(http_get(url, referer="https://www.douyin.com/"))
    words = data.get("word_list") or []
    label_map = {1: "新", 3: "热", 16: "辟谣", 4: "暖", 5: "沸"}
    n = 0
    for i, w in enumerate(words, 1):
        title = (w.get("word") or "").strip()
        if not title:
            continue
        label = label_map.get(int(w.get("label") or 0), "")
        conn.execute(
            "INSERT OR REPLACE INTO hot_snapshots(stat_date,platform,rank_pos,title,hot_value,label,url,extra) VALUES(?,?,?,?,?,?,?,?)",
            (stat_date, "douyin", i, title, int(w.get("hot_value") or 0), label, "", ""),
        )
        n += 1
    conn.commit()
    return n


def collect_baidu(conn: sqlite3.Connection, stat_date: str) -> int:
    html = http_get("https://top.baidu.com/board?tab=realtime", referer="https://top.baidu.com/")
    n = 0
    seen = set()
    # 页面内嵌 JSON：每个条目含 "word" / "hotScore" / "desc" / "url" / "hotTag"
    for m in re.finditer(r'\{[^{}]*"word":"((?:[^"\\]|\\.)*)"[^{}]*\}', html):
        blob = m.group(0)
        try:
            obj = json.loads(blob)
        except Exception:  # noqa: BLE001
            continue
        title = str(obj.get("word") or "").strip()
        if not title or title in seen:
            continue
        seen.add(title)
        n += 1
        tag = str(obj.get("hotTag") or "")
        label = "置顶" if obj.get("isTop") else ("新" if tag == "1" else "热" if tag == "3" else "")
        conn.execute(
            "INSERT OR REPLACE INTO hot_snapshots(stat_date,platform,rank_pos,title,hot_value,label,url,extra) VALUES(?,?,?,?,?,?,?,?)",
            (stat_date, "baidu", n, title, parse_count(str(obj.get("hotScore") or "0")) or 0, label,
             str(obj.get("url") or ""), str(obj.get("desc") or "")[:200]),
        )
    conn.commit()
    return n


def collect_toutiao(conn: sqlite3.Connection, stat_date: str) -> int:
    url = "https://www.toutiao.com/hot-event/hot-board/?origin=toutiao_pc"
    data = json.loads(http_get(url, referer="https://www.toutiao.com/"))
    items = data.get("data") or []
    n = 0
    for i, w in enumerate(items, 1):
        title = (w.get("Title") or "").strip()
        if not title:
            continue
        label = str(w.get("Label") or "")
        conn.execute(
            "INSERT OR REPLACE INTO hot_snapshots(stat_date,platform,rank_pos,title,hot_value,label,url,extra) VALUES(?,?,?,?,?,?,?,?)",
            (stat_date, "toutiao", i, title, parse_count(str(w.get("HotValue") or "0")) or 0, label,
             str(w.get("Url") or "").split("?")[0], ""),
        )
        n += 1
    conn.commit()
    return n


def collect_hot(conn: sqlite3.Connection, stat_date: str) -> None:
    for name, fn in (("抖音热搜", collect_douyin), ("百度热搜", collect_baidu), ("头条热榜", collect_toutiao)):
        try:
            n = fn(conn, stat_date)
            print(f"[hot] {name}: {n} 条")
        except Exception as e:  # noqa: BLE001
            print(f"[hot] {name}: 失败 {str(e)[:100]}")
        time.sleep(SLEEP)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["qidian", "qimao", "hot"], default=None)
    args = ap.parse_args()
    stat_date = today_cn()
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)
    print(f"[multi] 采集日期 {stat_date}")
    if args.only in (None, "qidian"):
        collect_qidian(conn, stat_date)
    if args.only in (None, "qimao"):
        collect_qimao(conn, stat_date)
    if args.only in (None, "hot"):
        collect_hot(conn, stat_date)
    conn.close()
    print("[multi] 全部完成")


if __name__ == "__main__":
    main()
