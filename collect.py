# -*- coding: utf-8 -*-
"""番茄小说榜单采集器（P0 版）。

数据来源：番茄小说官方公开榜单页（https://fanqienovel.com/rank）及其页面自身使用的
榜单查询接口。每天抓取一次全部分类（男频/女频 × 新书榜/阅读榜 × 各题材），
写入 SQLite，形成每日快照，并记录：
  - 字数、连载/完结状态、在读、排名
  - 跟踪期峰值（峰值在读 + 峰值日期 + 达到峰值时的字数）
  - 书名/简介版本（book_versions）
  - 变更事件（book_events）：书名变更、简介变更、字数跨 20 万/100 万、完结、首次上榜

用法：
    python collect.py                # 抓取当天数据（已存在则跳过）
    python collect.py --force        # 强制重抓
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fontmap import decode_text  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("FANQIE_DB") or os.path.join(ROOT, "data", "fanqie.db")

BASE = "https://fanqienovel.com"
RANK_PAGE = BASE + "/rank"
RANK_API = BASE + "/api/rank/category/list"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": RANK_PAGE,
}

CHANNELS = {"male": 1, "female": 0}
CHANNEL_NAMES = {"male": "男频", "female": "女频"}
# rankMold: 1=新书榜（30万字以下），2=阅读榜（30万字以上）
RANK_TYPES = {"new": 1, "read": 2}
RANK_TYPE_NAMES = {"new": "新书榜", "read": "阅读榜"}

PAGE_LIMIT = 50
SLEEP_SEC = 1.2
MAX_RETRY = 4

WORD_200K = 200000
WORD_1M = 1000000


def now_cn() -> str:
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")


def abs_hash(text) -> str:
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()


def http_get(url: str, timeout: int = 25) -> bytes:
    last_err = None
    for attempt in range(MAX_RETRY):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
                return raw
        except Exception as e:  # noqa: BLE001
            last_err = e
            if attempt < MAX_RETRY - 1:
                time.sleep(2 + attempt * 3)
    raise RuntimeError(f"请求失败 {url}: {last_err}")


def fetch_rank_meta_with_retry(rounds: int = 3, gap: int = 8) -> dict:
    """榜单首页偶发网络/结构抖动时多轮重试，避免单次失败拖垮整次采集。"""
    last_err = None
    for r in range(rounds):
        try:
            return fetch_rank_meta()
        except Exception as e:  # noqa: BLE001
            last_err = e
            print(f"[meta] 第 {r + 1}/{rounds} 轮获取失败: {e}")
            if r < rounds - 1:
                time.sleep(gap)
    raise RuntimeError(f"榜单首页获取失败（已重试 {rounds} 轮）: {last_err}")


def fetch_json(url: str) -> dict:
    raw = http_get(url)
    return json.loads(raw.decode("utf-8", errors="replace"))


def parse_initial_state(html: str) -> dict:
    marker = "window.__INITIAL_STATE__="
    i = html.find(marker)
    if i < 0:
        raise RuntimeError("页面结构变化：未找到 __INITIAL_STATE__")
    obj, _ = json.JSONDecoder().raw_decode(html[i + len(marker):])
    return obj


def fetch_rank_meta() -> dict:
    """从榜单首页拿到分类列表、榜单版本号、统计截止日。"""
    html = http_get(RANK_PAGE).decode("utf-8", errors="replace")
    state = parse_initial_state(html)
    rank = state.get("rank", {})
    cats = rank.get("rankCategoryTypeList") or {}
    if not cats.get("male") or not cats.get("female"):
        raise RuntimeError("页面结构变化：未找到分类列表")

    now = datetime.now(timezone(timedelta(hours=8)))
    m = re.search(r"统计时间截止至\s*(\d{1,2})-(\d{1,2})", html)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        stat_date = datetime(now.year, month, day)
        if stat_date > now + timedelta(days=1):
            stat_date = stat_date.replace(year=now.year - 1)
        stat_date = stat_date.strftime("%Y-%m-%d")
    else:
        stat_date = (now - timedelta(days=1)).strftime("%Y-%m-%d")

    return {
        "stat_date": stat_date,
        "rank_version": str(rank.get("rankVersion") or ""),
        "categories": cats,
        "fetched_at": now_cn(),
    }


def clean_text(s) -> str:
    if not s:
        return ""
    s = decode_text(str(s))
    s = re.sub(r"\s+", " ", s).strip()
    return s


def fetch_category_page(gender: int, mold: int, category_id: str, version: str, offset: int) -> dict:
    params = {
        "app_id": "2503",
        "rank_list_type": "3",
        "offset": str(offset),
        "limit": str(PAGE_LIMIT),
        "category_id": str(category_id),
        "rank_version": version,
        "gender": str(gender),
        "rankMold": str(mold),
    }
    url = RANK_API + "?" + urllib.parse.urlencode(params)
    data = fetch_json(url)
    if data.get("code") != 0:
        raise RuntimeError(f"接口返回异常: {data.get('code')} {data.get('msg')}")
    return data.get("data") or {}


def fetch_category(channel: str, rank_type: str, cat: dict, version: str) -> list[dict]:
    """抓取一个榜单分类的全部作品（最多 100 条，分页 50）。"""
    gender = CHANNELS[channel]
    mold = RANK_TYPES[rank_type]
    out: list[dict] = []
    offset = 0
    while offset < 200:
        data = fetch_category_page(gender, mold, cat["id"], version, offset)
        books = data.get("book_list") or []
        total = int(data.get("total_num") or 0)
        for b in books:
            out.append(normalize_book(b, channel, rank_type, cat))
        offset += PAGE_LIMIT
        if not books or offset >= min(total, 100):
            break
        time.sleep(SLEEP_SEC)
    return out


def normalize_book(b: dict, channel: str, rank_type: str, cat: dict) -> dict:
    book_id = str(b.get("bookId") or "")
    return {
        "book_id": book_id,
        "title": clean_text(b.get("bookName")),
        "author": clean_text(b.get("author")),
        "author_id": str(b.get("uid") or ""),
        "cover": b.get("thumbUri") or "",
        "abstract": clean_text(b.get("abstract"))[:2000],
        "channel": channel,
        "rank_type": rank_type,
        "category_id": str(cat["id"]),
        "category_name": cat["name"],
        "rank_pos": int(b.get("currentPos") or 0),
        "read_count": int(b.get("read_count") or b.get("readCount") or 0),
        "word_number": int(b.get("wordNumber") or 0),
        "creation_status": int(b.get("creationStatus") or 0),
        "rank_pos_diff": int(b.get("rankPosDiff") or 0),
        "last_chapter_title": clean_text(b.get("lastChapterTitle")),
        "last_chapter_update": int(b.get("lastChapterUpdateTime") or 0),
    }


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        CREATE TABLE IF NOT EXISTS books (
            book_id TEXT PRIMARY KEY,
            title TEXT,
            author TEXT,
            author_id TEXT,
            cover TEXT,
            abstract TEXT,
            channel TEXT,
            category_id TEXT,
            category_name TEXT,
            url TEXT,
            first_seen TEXT,
            last_seen TEXT,
            word_number INTEGER,
            creation_status INTEGER,
            last_chapter_title TEXT,
            last_chapter_update INTEGER
        );
        CREATE TABLE IF NOT EXISTS snapshots (
            stat_date TEXT NOT NULL,
            book_id TEXT NOT NULL,
            channel TEXT NOT NULL,
            rank_type TEXT NOT NULL,
            category_id TEXT NOT NULL,
            category_name TEXT NOT NULL,
            rank_pos INTEGER,
            read_count INTEGER,
            word_number INTEGER,
            creation_status INTEGER,
            rank_pos_diff INTEGER,
            PRIMARY KEY (stat_date, book_id)
        );
        CREATE INDEX IF NOT EXISTS idx_snap_date ON snapshots(stat_date);
        CREATE INDEX IF NOT EXISTS idx_snap_book ON snapshots(book_id);
        CREATE TABLE IF NOT EXISTS categories (
            channel TEXT NOT NULL,
            category_id TEXT NOT NULL,
            category_name TEXT NOT NULL,
            PRIMARY KEY (channel, category_id)
        );
        CREATE TABLE IF NOT EXISTS book_versions (
            book_id TEXT NOT NULL,
            stat_date TEXT NOT NULL,
            title TEXT,
            abstract TEXT,
            word_number INTEGER,
            creation_status INTEGER,
            captured_at TEXT,
            PRIMARY KEY (book_id, stat_date)
        );
        CREATE TABLE IF NOT EXISTS book_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_id TEXT NOT NULL,
            event_date TEXT NOT NULL,
            event_type TEXT NOT NULL,
            old_value TEXT,
            new_value TEXT,
            created_at TEXT,
            UNIQUE (book_id, event_date, event_type)
        );
        CREATE INDEX IF NOT EXISTS idx_events_book ON book_events(book_id);
        CREATE INDEX IF NOT EXISTS idx_events_date ON book_events(event_date);
        """
    )
    # 老库迁移：旧版 book_versions 用 captured_date 列，统一到 stat_date 结构
    vcols = {r[1] for r in conn.execute("PRAGMA table_info(book_versions)")}
    if vcols and "stat_date" not in vcols:
        conn.execute("ALTER TABLE book_versions RENAME TO book_versions_old")
        conn.execute("DROP TABLE book_versions_old")
        conn.execute(
            """
            CREATE TABLE book_versions (
                book_id TEXT NOT NULL,
                stat_date TEXT NOT NULL,
                title TEXT,
                abstract TEXT,
                word_number INTEGER,
                creation_status INTEGER,
                captured_at TEXT,
                PRIMARY KEY (book_id, stat_date)
            )
            """
        )
    # 版本表只存简介哈希（不存简介全文），否则数据库每天会膨胀好几 MB
    vcols2 = {r[1] for r in conn.execute("PRAGMA table_info(book_versions)")}
    if "abstract_hash" not in vcols2:
        conn.execute("ALTER TABLE book_versions ADD COLUMN abstract_hash TEXT")
    # 去掉旧版遗留的无用字段，减小数据库体积
    bcols0 = {r[1] for r in conn.execute("PRAGMA table_info(books)")}
    for legacy in ("init_title", "init_abstract"):
        if legacy in bcols0:
            try:
                conn.execute(f"ALTER TABLE books DROP COLUMN {legacy}")
            except sqlite3.OperationalError:
                pass
    # 增量字段（P0）：峰值、首次上榜字数、完结日期
    cols = {r[1] for r in conn.execute("PRAGMA table_info(books)")}
    for col, typ in (
        ("peak_read", "INTEGER"),
        ("peak_date", "TEXT"),
        ("peak_word", "INTEGER"),
        ("first_seen_word", "INTEGER"),
        ("completed_date", "TEXT"),
    ):
        if col not in cols:
            conn.execute(f"ALTER TABLE books ADD COLUMN {col} {typ}")


def add_event(conn: sqlite3.Connection, book_id: str, event_date: str, event_type: str, old_value, new_value) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO book_events(book_id, event_date, event_type, old_value, new_value, created_at) "
        "VALUES(?,?,?,?,?,?)",
        (book_id, event_date, event_type, str(old_value)[:400] if old_value is not None else None,
         str(new_value)[:400] if new_value is not None else None, now_cn()),
    )


def ensure_baseline(conn: sqlite3.Connection) -> None:
    """老库升级：把已有最新一期快照补成版本、峰值、首次上榜字数。"""
    if conn.execute("SELECT COUNT(*) FROM book_versions").fetchone()[0] > 0:
        return
    latest = conn.execute("SELECT MAX(stat_date) FROM snapshots").fetchone()[0]
    if not latest:
        return
    rows = conn.execute(
        """
        SELECT s.book_id, s.read_count, s.word_number, s.creation_status, b.title, b.abstract
        FROM snapshots s JOIN books b ON b.book_id = s.book_id
        WHERE s.stat_date = ?
        """,
        (latest,),
    ).fetchall()
    ts = now_cn()
    for book_id, read_count, word_number, creation_status, title, abstract in rows:
        conn.execute(
            "INSERT OR REPLACE INTO book_versions(book_id, stat_date, title, abstract, abstract_hash, word_number, creation_status, captured_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (book_id, latest, title, None, abs_hash(abstract), word_number, creation_status, ts),
        )
        conn.execute(
            "UPDATE books SET peak_read=?, peak_date=?, peak_word=?, first_seen_word=COALESCE(first_seen_word, ?), "
            "first_seen=COALESCE(first_seen, ?), last_seen=COALESCE(last_seen, ?) WHERE book_id=?",
            (read_count, latest, word_number, word_number, latest, latest, book_id),
        )
    conn.commit()
    print(f"[baseline] 已为 {latest} 的 {len(rows)} 本书补建版本与峰值基线")


def collect(force: bool = False) -> dict:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    meta = fetch_rank_meta_with_retry()
    stat_date = meta["stat_date"]
    version = meta["rank_version"]
    print(f"[meta] 统计截止日 {stat_date} | 榜单版本 {version} | 分类 男频{len(meta['categories']['male'])} 女频{len(meta['categories']['female'])}")

    conn = sqlite3.connect(DB_PATH)
    init_db(conn)
    ensure_baseline(conn)

    existing = conn.execute("SELECT COUNT(*) FROM snapshots WHERE stat_date=?", (stat_date,)).fetchone()[0]
    if existing and not force:
        print(f"[skip] {stat_date} 已有 {existing} 条快照，跳过（--force 可重抓）")
        conn.close()
        return meta

    rows: list[dict] = []
    tasks = []
    for channel in ("male", "female"):
        for rank_type in ("new", "read"):
            for cat in meta["categories"][channel]:
                tasks.append((channel, rank_type, cat))

    total_tasks = len(tasks)
    for i, (channel, rank_type, cat) in enumerate(tasks, 1):
        label = f"{CHANNEL_NAMES[channel]}·{RANK_TYPE_NAMES[rank_type]}·{cat['name']}"
        try:
            books = fetch_category(channel, rank_type, cat, version)
            rows.extend(books)
            print(f"[{i:02d}/{total_tasks}] {label}: {len(books)} 本")
        except Exception as e:  # noqa: BLE001
            print(f"[{i:02d}/{total_tasks}] {label}: 失败 {e}")
        time.sleep(SLEEP_SEC)

    if not rows:
        conn.close()
        raise RuntimeError("没有抓到任何数据，终止")

    # 同一本书理论上只属于一个榜；若同时出现（字数跨过 30 万），保留在读更高的那条
    best: dict[str, dict] = {}
    for r in rows:
        old = best.get(r["book_id"])
        if old is None or r["read_count"] > old["read_count"]:
            best[r["book_id"]] = r
    deduped = list(best.values())

    # 上一期快照（用于对比）
    if force:
        conn.execute("DELETE FROM snapshots WHERE stat_date=?", (stat_date,))
        conn.execute("DELETE FROM book_events WHERE event_date=?", (stat_date,))
        conn.execute("DELETE FROM book_versions WHERE stat_date=?", (stat_date,))
        conn.commit()
    prev_date = conn.execute("SELECT MAX(stat_date) FROM snapshots WHERE stat_date < ?", (stat_date,)).fetchone()[0]

    now = meta["fetched_at"]
    prev_snap: dict[str, tuple] = {}
    if prev_date:
        for bid, wn, cs in conn.execute(
            "SELECT book_id, word_number, creation_status FROM snapshots WHERE stat_date=?", (prev_date,)
        ):
            prev_snap[bid] = (wn, cs)

    old_books: dict[str, tuple] = {}
    for bid, title, abstract, wn, cs, first_seen, first_seen_word, peak_read, peak_date, peak_word, completed_date in conn.execute(
        "SELECT book_id,title,abstract,word_number,creation_status,first_seen,first_seen_word,peak_read,peak_date,peak_word,completed_date FROM books"
    ):
        old_books[bid] = (title, abstract, wn, cs, first_seen, first_seen_word, peak_read, peak_date, peak_word, completed_date)

    # 上一期版本：事件对比以“上一期快照时的书名/简介/字数/状态”为准，
    # 这样 --force 重跑同一天时，即使 books 已被更新，也能重新检测出事件。
    prev_versions: dict[str, tuple] = {}
    if prev_date:
        for bid, t, a, ah, w, cs in conn.execute(
            "SELECT book_id, title, abstract, abstract_hash, word_number, creation_status FROM book_versions WHERE stat_date=?",
            (prev_date,),
        ):
            prev_versions[bid] = (t, a, ah or abs_hash(a), w, cs)

    events_count = 0
    for r in deduped:
        bid = r["book_id"]
        old = old_books.get(bid)
        title, abstract, word, status, read_count = r["title"], r["abstract"], r["word_number"], r["creation_status"], r["read_count"]

        if old:
            o_title, o_abs, o_word, o_status, o_first, o_first_word, o_peak, o_peak_date, o_peak_word, o_completed = old
            first_seen = o_first or stat_date
            first_seen_word = o_first_word if o_first_word is not None else word
            # 峰值：只有严格超过才更新
            if o_peak is None or read_count > o_peak:
                peak_read, peak_date, peak_word = read_count, stat_date, word
            else:
                peak_read, peak_date, peak_word = o_peak, o_peak_date, o_peak_word
            completed_date = o_completed
            if o_status == 1 and status == 0:
                completed_date = stat_date
        else:
            o_title = o_abs = None
            o_word = prev_snap.get(bid, (word, status))[0] if prev_date else word
            o_status = prev_snap.get(bid, (word, status))[1] if prev_date else status
            first_seen = stat_date
            first_seen_word = word
            peak_read, peak_date, peak_word = read_count, stat_date, word
            completed_date = None

        # 事件（只在有上一期数据时记录；首日基线不算事件）
        # 是否新上榜以“上一期快照里有没有它”为准，--force 重跑时也能正确重建 first_seen
        if prev_date:
            if bid not in prev_snap:
                add_event(conn, bid, stat_date, "first_seen", "", title)
                events_count += 1
            elif old is not None:
                pv = prev_versions.get(bid)
                if pv is not None:
                    c_title, c_abs, c_abs_hash, c_word, c_status = pv
                else:
                    c_title, c_abs, c_abs_hash, c_word, c_status = o_title, o_abs, abs_hash(o_abs), o_word, o_status
                if c_title is not None and c_title != title:
                    add_event(conn, bid, stat_date, "title_change", c_title, title)
                    events_count += 1
                if c_abs_hash is not None and c_abs_hash != abs_hash(abstract):
                    old_txt = c_abs if c_abs is not None else (o_abs or "")
                    add_event(conn, bid, stat_date, "abstract_change", old_txt[:400], (abstract or "")[:400])
                    events_count += 1
                if c_word is not None and c_word < WORD_200K <= word:
                    add_event(conn, bid, stat_date, "word_200k", c_word, word)
                    events_count += 1
                if c_word is not None and c_word < WORD_1M <= word:
                    add_event(conn, bid, stat_date, "word_1m", c_word, word)
                    events_count += 1
                if c_status == 1 and status == 0:
                    add_event(conn, bid, stat_date, "completed", "连载中", "已完结")
                    events_count += 1

        conn.execute(
            """
            INSERT INTO books(book_id,title,author,author_id,cover,abstract,channel,category_id,category_name,
                              url,first_seen,last_seen,word_number,creation_status,last_chapter_title,last_chapter_update,
                              peak_read,peak_date,peak_word,first_seen_word,completed_date)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(book_id) DO UPDATE SET
                title=excluded.title, author=excluded.author, author_id=excluded.author_id,
                cover=excluded.cover, abstract=excluded.abstract, channel=excluded.channel,
                category_id=excluded.category_id, category_name=excluded.category_name,
                last_seen=excluded.last_seen, word_number=excluded.word_number,
                creation_status=excluded.creation_status, last_chapter_title=excluded.last_chapter_title,
                last_chapter_update=excluded.last_chapter_update,
                peak_read=excluded.peak_read, peak_date=excluded.peak_date, peak_word=excluded.peak_word,
                first_seen_word=excluded.first_seen_word, completed_date=excluded.completed_date
            """,
            (
                bid, title, r["author"], r["author_id"], r["cover"], abstract,
                r["channel"], r["category_id"], r["category_name"],
                f"{BASE}/page/{bid}", first_seen, stat_date,
                word, status, r["last_chapter_title"], r["last_chapter_update"],
                peak_read, peak_date, peak_word, first_seen_word, completed_date,
            ),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO snapshots(stat_date,book_id,channel,rank_type,category_id,category_name,rank_pos,
                                             read_count,word_number,creation_status,rank_pos_diff)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                stat_date, bid, r["channel"], r["rank_type"], r["category_id"], r["category_name"],
                r["rank_pos"], read_count, word, status, r["rank_pos_diff"],
            ),
        )
        conn.execute(
            "INSERT OR REPLACE INTO book_versions(book_id, stat_date, title, abstract, abstract_hash, word_number, creation_status, captured_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (bid, stat_date, title, None, abs_hash(abstract), word, status, now),
        )

    for channel in ("male", "female"):
        for cat in meta["categories"][channel]:
            conn.execute(
                "INSERT INTO categories(channel,category_id,category_name) VALUES(?,?,?) "
                "ON CONFLICT(channel,category_id) DO UPDATE SET category_name=excluded.category_name",
                (channel, str(cat["id"]), cat["name"]),
            )
    for k, v in {
        "last_stat_date": stat_date,
        "last_fetched_at": now,
        "last_rank_version": version,
        "last_total_books": str(len(deduped)),
    }.items():
        conn.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))
    conn.commit()
    conn.close()
    print(f"[done] {stat_date} 共 {len(deduped)} 本（原始 {len(rows)} 条），新增事件 {events_count} 条")
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="覆盖当天已有快照")
    args = ap.parse_args()
    collect(force=args.force)
