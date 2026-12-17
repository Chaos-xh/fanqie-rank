# -*- coding: utf-8 -*-
"""番茄小说作品标签采集器。

数据来源：每本书的公开详情页 https://fanqienovel.com/page/{bookId}，
页面内嵌 __INITIAL_STATE__.page.categoryV2（JSON 字符串），包含每本书的公开标签：
  - 主分类（MainCategory=true，如 都市脑洞 / 西方奇幻）
  - 其它标签（如 穿越 / 系统 / 直播 / 多女主 / 无敌 / 搞笑轻松 / 扮猪吃虎 …）
每个标签带 Dim（维度）、ExternalDesc（官方一句话说明）、Gender。

写入 book_tags(book_id, tag_name, dim, is_main, gender, first_seen, last_seen)
和 tag_info(tag_name, dim, desc)。

用法：
    python collect_tags.py                 # 只补抓还没有标签的书 + 超过 7 天没刷新的书
    python collect_tags.py --all           # 强制重抓全部
    python collect_tags.py --limit 50      # 只抓 50 本（测试用）
    python collect_tags.py --workers 6
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import random
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fontmap import decode_text  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("FANQIE_DB") or os.path.join(ROOT, "data", "fanqie.db")

BASE = "https://fanqienovel.com"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": BASE + "/rank",
}
MAX_RETRY = 4
STALE_DAYS = 7
# 被限流（HTTP 444/429/403）时的全局冷却
COOLDOWN = {"until": 0.0}
COOLDOWN_LOCK = threading.Lock()


def wait_cooldown() -> None:
    while True:
        with COOLDOWN_LOCK:
            remain = COOLDOWN["until"] - time.time()
        if remain <= 0:
            return
        time.sleep(min(remain, 5) + random.random())


def trigger_cooldown(seconds: float) -> None:
    with COOLDOWN_LOCK:
        COOLDOWN["until"] = max(COOLDOWN["until"], time.time() + seconds)


def now_cn() -> str:
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")


def today_cn() -> str:
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")


def http_get(url: str, timeout: int = 20) -> bytes:
    last_err = None
    for attempt in range(MAX_RETRY):
        wait_cooldown()
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
                return raw
        except urllib.error.HTTPError as e:  # noqa: PERF203
            last_err = e
            if e.code in (444, 429, 403, 503, 502):
                cd = 25 + attempt * 20
                trigger_cooldown(cd)
                time.sleep(cd * random.uniform(0.8, 1.2))
            elif e.code == 404:
                raise RuntimeError(f"请求失败 {url}: HTTP 404（作品可能已下架）") from e
            else:
                time.sleep(2 + attempt * 3)
        except Exception as e:  # noqa: BLE001
            last_err = e
            if attempt < MAX_RETRY - 1:
                time.sleep(2 + attempt * 3 + random.random())
    raise RuntimeError(f"请求失败 {url}: {last_err}")


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS book_tags (
            book_id TEXT NOT NULL,
            tag_name TEXT NOT NULL,
            dim INTEGER,
            is_main INTEGER DEFAULT 0,
            gender INTEGER,
            first_seen TEXT,
            last_seen TEXT,
            PRIMARY KEY (book_id, tag_name)
        );
        CREATE INDEX IF NOT EXISTS idx_tags_name ON book_tags(tag_name);
        CREATE TABLE IF NOT EXISTS tag_info (
            tag_name TEXT PRIMARY KEY,
            dim INTEGER,
            gender INTEGER,
            description TEXT
        );
        """
    )


def parse_tags(html: str) -> tuple[list[dict], dict]:
    """返回 (tags, tag_desc)。tags: [{name, dim, main, gender}]"""
    items = None
    # 优先直接从 HTML 中抠出 "categoryV2":"..."（比解析整个 __INITIAL_STATE__ 更快、更稳）
    m = re.search(r'"categoryV2":"((?:[^"\\]|\\.)*)"', html)
    if m:
        try:
            items = json.loads(json.loads('"' + m.group(1) + '"'))
        except Exception:  # noqa: BLE001
            items = None
    if items is None:
        marker = "window.__INITIAL_STATE__="
        i = html.find(marker)
        if i < 0:
            raise RuntimeError("页面结构变化：未找到 __INITIAL_STATE__")
        try:
            state, _ = json.JSONDecoder().raw_decode(html[i + len(marker):])
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"页面 JSON 解析失败: {e}") from e
        page = state.get("page") or {}
        raw = page.get("categoryV2") or "[]"
        items = json.loads(raw) if isinstance(raw, str) else raw
    tags: list[dict] = []
    desc: dict[str, str] = {}
    seen = set()
    for it in items:
        name = decode_text(str(it.get("Name") or "")).strip()
        name = re.sub(r"\s+", "", name)
        if not name or name in seen:
            continue
        seen.add(name)
        tags.append(
            {
                "name": name,
                "dim": int(it.get("Dim") or 0),
                "main": 1 if it.get("MainCategory") else 0,
                "gender": int(it.get("Gender") or 0),
            }
        )
        d = decode_text(str(it.get("ExternalDesc") or "")).strip()
        if d:
            desc[name] = d
    if not tags:
        # 兜底：从渲染后的页面标签 span 里取（没有维度信息）
        for name in re.findall(r'info-label-grey">([^<]+)<', html):
            name = decode_text(name).strip()
            if name and name not in seen:
                seen.add(name)
                tags.append({"name": name, "dim": 0, "main": 0, "gender": 0})
    return tags, desc


def fetch_book_tags(book_id: str) -> tuple[list[dict], dict]:
    html = http_get(f"{BASE}/page/{book_id}").decode("utf-8", errors="replace")
    return parse_tags(html)


def save_book(conn: sqlite3.Connection, book_id: str, tags: list[dict], desc: dict, ts: str) -> None:
    old = {r[0] for r in conn.execute("SELECT tag_name FROM book_tags WHERE book_id=?", (book_id,))}
    new = {t["name"] for t in tags}
    for t in tags:
        conn.execute(
            """
            INSERT INTO book_tags(book_id, tag_name, dim, is_main, gender, first_seen, last_seen)
            VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(book_id, tag_name) DO UPDATE SET
                dim=excluded.dim, is_main=excluded.is_main, gender=excluded.gender, last_seen=excluded.last_seen
            """,
            (book_id, t["name"], t["dim"], t["main"], t["gender"], ts, ts),
        )
        if t["name"] in desc:
            conn.execute(
                "INSERT INTO tag_info(tag_name, dim, gender, description) VALUES(?,?,?,?) "
                "ON CONFLICT(tag_name) DO UPDATE SET dim=excluded.dim, gender=excluded.gender, description=excluded.description",
                (t["name"], t["dim"], t["gender"], desc[t["name"]][:200]),
            )
    for gone in old - new:
        conn.execute("DELETE FROM book_tags WHERE book_id=? AND tag_name=?", (book_id, gone))


def pick_targets(conn: sqlite3.Connection, refresh_all: bool, limit: int) -> list[str]:
    books = [r[0] for r in conn.execute("SELECT book_id FROM books ORDER BY COALESCE(peak_read, 0) DESC, book_id")]
    if not books:
        books = [r[0] for r in conn.execute("SELECT DISTINCT book_id FROM snapshots")]
    if refresh_all:
        targets = books
    else:
        have = {}
        for bid, last in conn.execute("SELECT book_id, MAX(last_seen) FROM book_tags GROUP BY book_id"):
            have[bid] = last or ""
        cutoff = (datetime.now(timezone(timedelta(hours=8))) - timedelta(days=STALE_DAYS)).strftime("%Y-%m-%d")
        targets = [b for b in books if have.get(b, "") < cutoff]
    return targets[:limit] if limit > 0 else targets


def collect_tags(refresh_all: bool = False, limit: int = 0, workers: int = 2, max_minutes: float = 0) -> None:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    init_db(conn)
    targets = pick_targets(conn, refresh_all, limit)
    total = len(targets)
    print(f"[tags] 待抓取 {total} 本，并发 {workers}")
    if not total:
        conn.close()
        return

    lock = threading.Lock()
    stop = threading.Event()
    ts = now_cn()
    ok = fail = skipped = 0
    done = 0
    fail_ids: list[str] = []
    t0 = time.time()

    def work(bid: str):
        if stop.is_set():
            return bid, None
        time.sleep(random.uniform(0.45, 0.9))
        if stop.is_set():
            return bid, None
        return bid, fetch_book_tags(bid)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(work, bid) for bid in targets]
        for fut in as_completed(futs):
            done += 1
            if max_minutes and (time.time() - t0) > max_minutes * 60:
                stop.set()
            bid = None
            try:
                bid, res = fut.result()
                if res is None:
                    with lock:
                        skipped += 1
                    continue
                tags, desc = res
                with lock:
                    save_book(conn, bid, tags, desc, ts)
                    ok += 1
                    if done % 50 == 0:
                        conn.commit()
                        elapsed = time.time() - t0
                        rate = done / elapsed if elapsed > 0 else 0
                        eta = (total - done) / rate if rate > 0 else 0
                        print(f"[tags] {done}/{total} 成功 {ok} 失败 {fail} | {rate:.1f} 本/秒 | 预计剩余 {eta/60:.1f} 分钟", flush=True)
            except Exception as e:  # noqa: BLE001
                with lock:
                    fail += 1
                    if bid:
                        fail_ids.append(bid)
                    if fail <= 5 or fail % 50 == 0:
                        print(f"[tags] 失败 #{fail} {bid}: {str(e)[:120]}", flush=True)
    conn.commit()
    conn.close()
    print(f"[tags] 完成：成功 {ok}，失败 {fail}，因到时跳过 {skipped}，耗时 {(time.time()-t0)/60:.1f} 分钟")
    if fail_ids:
        print("[tags] 失败样例:", fail_ids[:10])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="强制重抓全部书籍")
    ap.add_argument("--limit", type=int, default=0, help="只抓前 N 本")
    ap.add_argument("--workers", type=int, default=2, help="并发数")
    ap.add_argument("--max-minutes", type=float, default=0, help="最长运行时间（分钟），到时优雅退出并保留已抓进度；0=不限")
    args = ap.parse_args()
    collect_tags(refresh_all=args.all, limit=args.limit, workers=args.workers, max_minutes=args.max_minutes)
