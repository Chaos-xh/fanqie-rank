# -*- coding: utf-8 -*-
"""把数据库里的每日快照计算成前端需要的榜单数据。

输出（web/data/）：
    meta.json          统计日期、基准日期、汇总数字、分类列表（含每日趋势、热门标签）
    books-male.json    男频全部作品（含日增、日增幅、排名变化、标签、峰值）
    books-female.json  女频全部作品
    history.json       每本书的在读历史曲线（最多保留最近 120 天）
    events.json        变更动态（书名/简介变更、字数里程碑、完结、新上榜）
    tags.json          标签大盘（全部 / 男频 / 女频）：在读、日增、新书、趋势、代表作品
    multi.json         其他渠道榜：起点（10 榜）、七猫（男/女 × 类型 × 日/月）、热搜（抖音/百度/头条）

用法：
    python build.py
环境变量：FANQIE_DB、FANQIE_OUT
"""
from __future__ import annotations

import json
import os
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("FANQIE_DB") or os.path.join(ROOT, "data", "fanqie.db")
WEB_DATA = os.environ.get("FANQIE_OUT") or os.path.join(ROOT, "web", "data")

CHANNEL_NAMES = {"male": "男频", "female": "女频"}
RANK_TYPE_NAMES = {"new": "新书榜", "read": "阅读榜"}
MIN_READS = 1000
HISTORY_DAYS = 120


def load(conn: sqlite3.Connection):
    dates = [r[0] for r in conn.execute("SELECT DISTINCT stat_date FROM snapshots ORDER BY stat_date")]
    if not dates:
        raise RuntimeError("数据库里没有快照，先运行 collect.py")
    latest = dates[-1]
    prev = dates[-2] if len(dates) >= 2 else None
    keep_dates = dates[-HISTORY_DAYS:]
    keep_set = set(keep_dates)

    cur = conn.execute(
        """
        SELECT s.book_id, s.channel, s.rank_type, s.category_id, s.category_name, s.rank_pos,
               s.read_count, s.word_number, s.creation_status,
               b.title, b.author, b.cover, b.abstract,
               b.peak_read, b.peak_date, b.peak_word, b.first_seen_word, b.completed_date, b.first_seen
        FROM snapshots s JOIN books b ON b.book_id = s.book_id
        WHERE s.stat_date = ?
        """,
        (latest,),
    )
    cols = [d[0] for d in cur.description]
    latest_rows = [dict(zip(cols, r)) for r in cur.fetchall()]

    prev_map = {}
    if prev:
        for r in conn.execute("SELECT book_id, rank_pos, read_count FROM snapshots WHERE stat_date=?", (prev,)):
            prev_map[r[0]] = {"rank_pos": r[1], "read_count": r[2]}

    hist: dict[str, list] = {}
    for book_id, d, rc in conn.execute("SELECT book_id, stat_date, read_count FROM snapshots ORDER BY stat_date"):
        if d in keep_set:
            hist.setdefault(book_id, []).append([d, rc])

    cat_hist: dict[tuple, list] = defaultdict(list)
    for d, ch, cid, total, cnt in conn.execute(
        "SELECT stat_date, channel, category_id, SUM(read_count), COUNT(*) FROM snapshots "
        "WHERE stat_date >= ? GROUP BY stat_date, channel, category_id ORDER BY stat_date",
        (keep_dates[0],),
    ):
        cat_hist[(ch, cid)].append([d, total or 0, cnt or 0])

    events = []
    try:
        for r in conn.execute(
            """
            SELECT e.event_date, e.book_id, e.event_type, e.old_value, e.new_value, b.title, b.channel, b.category_name
            FROM book_events e LEFT JOIN books b ON b.book_id = e.book_id
            ORDER BY e.event_date DESC, e.id DESC LIMIT 1000
            """
        ):
            events.append(
                {
                    "date": r[0], "bookId": r[1], "type": r[2], "oldValue": r[3] or "", "newValue": r[4] or "",
                    "title": r[5] or "", "channel": r[6] or "", "categoryName": r[7] or "",
                }
            )
    except sqlite3.OperationalError:
        events = []

    tags_by_book: dict[str, list] = defaultdict(list)
    tag_desc: dict[str, str] = {}
    try:
        for bid, name, dim, is_main, gender in conn.execute(
            "SELECT book_id, tag_name, dim, is_main, gender FROM book_tags ORDER BY is_main DESC, dim, tag_name"
        ):
            tags_by_book[bid].append(name)
        for name, desc in conn.execute("SELECT tag_name, description FROM tag_info"):
            if desc:
                tag_desc[name] = desc
    except sqlite3.OperationalError:
        pass

    return dates, keep_dates, latest, prev, latest_rows, prev_map, hist, cat_hist, events, tags_by_book, tag_desc


def days_between(a: str, b: str) -> int:
    da = datetime.strptime(a, "%Y-%m-%d")
    db = datetime.strptime(b, "%Y-%m-%d")
    return max(1, (db - da).days)


# ---------------- 其他渠道（起点 / 七猫 / 热搜） ----------------
QD_BOARDS_META = [
    ("yuepiao", "月票榜", "月票", "起点月票榜：按当月读者投出的月票数排行"),
    ("hotsales", "畅销榜", "畅销", "起点畅销榜：按作品近期销售/订阅表现排行"),
    ("readindex", "阅读榜", "阅读", "起点阅读榜：按作品阅读热度排行"),
    ("rec", "推荐榜", "推荐", "起点推荐榜：按编辑推荐与读者口碑综合排行"),
    ("newbook", "新书榜", "新书", "起点新书榜：近期上架新书排行"),
    ("update", "更新榜", "更新", "起点更新榜：按近期更新与追读活跃度排行"),
    ("sign", "签约榜", "签约", "起点签约榜：新签约作品排行"),
    ("newfans", "书友榜", "书友", "起点书友榜：按新增书友/收藏排行"),
    ("newauthor", "新人榜", "新人", "起点新人榜：新人作者作品排行"),
    ("sanjiang", "三江推荐", "推荐期", "起点三江推荐：每周由编辑挑选的潜力新书，展示推荐周期（非名次型榜单，按页面顺序排列）"),
]
QM_CHANNELS = [("boy", "男生"), ("girl", "女生")]
QM_TYPES = [("hot", "大热榜"), ("new", "新书榜"), ("over", "完结榜"), ("collect", "收藏榜"), ("update", "更新榜")]
QM_PERIODS = [("date", "日榜"), ("month", "月榜")]
HOT_PLATFORMS = [
    ("douyin", "抖音热搜", "抖音热榜（公开热榜接口），热度为平台展示的热度值"),
    ("baidu", "百度热搜", "百度实时热搜榜，热度为平台展示的热度指数"),
    ("toutiao", "今日头条热榜", "今日头条热榜，热度为平台展示的热度值"),
]


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _q(conn: sqlite3.Connection, sql: str, args=()) -> list[dict]:
    cur = conn.execute(sql, args)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def build_multi(conn: sqlite3.Connection) -> dict:
    """读取 qd_snapshots / qm_snapshots / hot_snapshots，生成 multi.json 所需结构。

    每个榜单都与该表自己的上一期（上一个不同 stat_date）对比：
      排名变化 = 上期名次 − 本期名次（正数 = 上升）；数值变化 = 本期 − 上期；上期不在榜记为 isNew。
    首期（没有上一期）时所有变化为 None、isNew 为 False。
    """
    out = {}

    # ---------- 起点 ----------
    # 每个榜各自取最近一期与上一期：某个榜某天抓取失败时回退显示它的上一期，不会整榜消失
    if _table_exists(conn, "qd_snapshots"):
        bdates: dict[str, list] = defaultdict(list)
        for r in _q(conn, "SELECT DISTINCT board, stat_date FROM qd_snapshots ORDER BY stat_date"):
            bdates[r["board"]].append(r["stat_date"])
        boards = []
        latest_all = None
        any_delta = False
        for key, name, metric, desc in QD_BOARDS_META:
            ds = bdates.get(key, [])
            if not ds:
                continue
            latest = ds[-1]
            prev = ds[-2] if len(ds) >= 2 else None
            latest_all = max(latest_all or latest, latest)
            prev_map = {}
            if prev:
                for r in _q(conn, "SELECT channel, book_id, rank_pos, score_value FROM qd_snapshots WHERE stat_date=? AND board=?", (prev, key)):
                    prev_map[(r["channel"], r["book_id"])] = (r["rank_pos"], r["score_value"])
            rows = _q(
                conn,
                "SELECT channel, rank_pos, book_id, title, author, category, word_number, score_text, score_value, "
                "abstract, cover, url, extra FROM qd_snapshots WHERE stat_date=? AND board=? ORDER BY channel, rank_pos",
                (latest, key),
            )
            items = []
            for r in rows:
                p = prev_map.get((r["channel"], r["book_id"])) if prev else None
                rank_change = (p[0] - r["rank_pos"]) if (p and p[0] is not None) else None
                score_delta = (r["score_value"] - p[1]) if (p and p[1] is not None and r["score_value"] is not None) else None
                items.append({
                    "rank": r["rank_pos"],
                    "prevRank": p[0] if p else None,
                    "rankChange": rank_change,
                    "isNew": bool(prev and p is None),
                    "bookId": r["book_id"],
                    "title": r["title"] or "",
                    "author": r["author"] or "",
                    "category": r["category"] or "",
                    "wordNumber": r["word_number"] or 0,
                    "scoreText": r["score_text"] or "",
                    "scoreValue": r["score_value"],
                    "prevScoreValue": p[1] if p else None,
                    "scoreDelta": score_delta,
                    "abstract": (r["abstract"] or "")[:120],
                    "cover": r["cover"] or "",
                    "url": r["url"] or "",
                    "extra": r["extra"] or "",
                })
            if not items:
                continue
            has_value = any(x["scoreValue"] is not None for x in items)
            boards.append({
                "key": key, "name": name,
                "metric": (metric if has_value else (metric if key == "sanjiang" else "")),
                "hasValue": has_value, "desc": desc, "items": items,
                "statDate": latest, "prevDate": prev, "hasDelta": prev is not None,
            })
            any_delta = any_delta or prev is not None
        out["qidian"] = {"statDate": latest_all, "prevDate": None, "hasDelta": any_delta, "boards": boards}

    # ---------- 七猫 ----------
    if _table_exists(conn, "qm_snapshots"):
        kdates: dict[tuple, list] = defaultdict(list)
        for r in _q(conn, "SELECT DISTINCT channel, board, period, stat_date FROM qm_snapshots ORDER BY stat_date"):
            kdates[(r["channel"], r["board"], r["period"])].append(r["stat_date"])
        boards = []
        latest_all = None
        any_delta = False
        for ch, ch_name in QM_CHANNELS:
            for typ, typ_name in QM_TYPES:
                for period, period_name in QM_PERIODS:
                    ds = kdates.get((ch, typ, period), [])
                    latest = ds[-1] if ds else None
                    prev = ds[-2] if len(ds) >= 2 else None
                    if latest:
                        latest_all = max(latest_all or latest, latest)
                    prev_map = {}
                    if prev:
                        for r in _q(conn, "SELECT book_id, rank_pos, heat_value FROM qm_snapshots WHERE stat_date=? AND channel=? AND board=? AND period=?", (prev, ch, typ, period)):
                            prev_map[r["book_id"]] = (r["rank_pos"], r["heat_value"])
                    rows = _q(
                        conn,
                        "SELECT rank_pos, book_id, title, author, category, sub_category, status, word_number, heat_text, heat_value, "
                        "abstract, cover, url FROM qm_snapshots WHERE stat_date=? AND channel=? AND board=? AND period=? ORDER BY rank_pos",
                        (latest, ch, typ, period),
                    ) if latest else []
                    items = []
                    for r in rows:
                        p = prev_map.get(r["book_id"]) if prev else None
                        rank_change = (p[0] - r["rank_pos"]) if (p and p[0] is not None) else None
                        heat_delta = (r["heat_value"] - p[1]) if (p and p[1] is not None and r["heat_value"] is not None) else None
                        items.append({
                            "rank": r["rank_pos"],
                            "prevRank": p[0] if p else None,
                            "rankChange": rank_change,
                            "isNew": bool(prev and p is None),
                            "bookId": r["book_id"],
                            "title": r["title"] or "",
                            "author": r["author"] or "",
                            "category": r["category"] or "",
                            "subCategory": r["sub_category"] or "",
                            "status": r["status"] or "",
                            "wordNumber": r["word_number"] or 0,
                            "heatText": r["heat_text"] or "",
                            "heatValue": r["heat_value"],
                            "prevHeatValue": p[1] if p else None,
                            "heatDelta": heat_delta,
                            "abstract": (r["abstract"] or "")[:120],
                            "cover": r["cover"] or "",
                            "url": r["url"] or "",
                        })
                    has_value = any(x["heatValue"] is not None for x in items)
                    boards.append({
                        "key": f"{ch}|{typ}|{period}", "channel": ch, "channelName": ch_name,
                        "board": typ, "boardName": typ_name, "period": period, "periodName": period_name,
                        "metric": "热度" if has_value else "", "hasValue": has_value, "items": items,
                        "statDate": latest, "prevDate": prev, "hasDelta": prev is not None,
                    })
                    any_delta = any_delta or (prev is not None and bool(items))
        out["qimao"] = {"statDate": latest_all, "prevDate": None, "hasDelta": any_delta, "boards": boards}

    # ---------- 热搜 ----------
    if _table_exists(conn, "hot_snapshots"):
        pdates: dict[str, list] = defaultdict(list)
        for r in _q(conn, "SELECT DISTINCT platform, stat_date FROM hot_snapshots ORDER BY stat_date"):
            pdates[r["platform"]].append(r["stat_date"])
        platforms = []
        latest_all = None
        any_delta = False
        known = {k for k, _, _ in HOT_PLATFORMS}
        for key, name, desc in HOT_PLATFORMS + [(p, p, "") for p in pdates if p not in known]:
            ds = pdates.get(key, [])
            if not ds:
                continue
            latest = ds[-1]
            prev = ds[-2] if len(ds) >= 2 else None
            latest_all = max(latest_all or latest, latest)
            prev_map = {}
            if prev:
                for r in _q(conn, "SELECT title, rank_pos, hot_value FROM hot_snapshots WHERE stat_date=? AND platform=?", (prev, key)):
                    prev_map[r["title"]] = (r["rank_pos"], r["hot_value"])
            items = []
            for r in _q(conn, "SELECT rank_pos, title, hot_value, label, url, extra FROM hot_snapshots WHERE stat_date=? AND platform=? ORDER BY rank_pos", (latest, key)):
                p = prev_map.get(r["title"]) if prev else None
                rank_change = (p[0] - r["rank_pos"]) if (p and p[0] is not None) else None
                hot_delta = (r["hot_value"] - p[1]) if (p and p[1] is not None and r["hot_value"] is not None) else None
                items.append({
                    "rank": r["rank_pos"],
                    "prevRank": p[0] if p else None,
                    "rankChange": rank_change,
                    "isNew": bool(prev and p is None),
                    "title": r["title"] or "",
                    "hotValue": r["hot_value"],
                    "prevHotValue": p[1] if p else None,
                    "hotDelta": hot_delta,
                    "label": r["label"] or "",
                    "url": r["url"] or "",
                    "extra": r["extra"] or "",
                })
            if not items:
                continue
            platforms.append({"key": key, "name": name, "desc": desc, "metric": "热度",
                              "hasValue": any(x["hotValue"] is not None for x in items), "items": items,
                              "statDate": latest, "prevDate": prev, "hasDelta": prev is not None})
            any_delta = any_delta or prev is not None
        out["hot"] = {"statDate": latest_all, "prevDate": None, "hasDelta": any_delta, "platforms": platforms}

    return out


def main():
    os.makedirs(WEB_DATA, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    dates, keep_dates, latest, prev, rows, prev_map, hist, cat_hist, events, tags_by_book, tag_desc = load(conn)
    multi = build_multi(conn)
    conn.close()

    span_days = days_between(prev, latest) if prev else 0
    # 官方新书榜会收录在读不足 1000 的作品（实测最低 210），属于官方榜单逻辑，全部保留
    books = []
    for r in rows:
        p = prev_map.get(r["book_id"]) if prev else None
        delta = delta_pct = rank_change = None
        is_new = False
        if prev:
            if p:
                delta = r["read_count"] - p["read_count"]
                if p["read_count"] > 0:
                    delta_pct = round(delta / p["read_count"] * 100, 2)
                rank_change = p["rank_pos"] - r["rank_pos"]
            else:
                is_new = True
        b = {
            "id": r["book_id"],
            "title": r["title"],
            "author": r["author"],
            "cover": r["cover"],
            "channel": r["channel"],
            "categoryId": r["category_id"],
            "categoryName": r["category_name"],
            "rankType": r["rank_type"],
            "rankPos": r["rank_pos"],
            "readCount": r["read_count"],
            "wordNumber": r["word_number"],
            "creationStatus": r["creation_status"],
            "abstract": (r["abstract"] or "")[:110],
            "peakRead": r["peak_read"],
            "peakDate": r["peak_date"],
            "peakWord": r["peak_word"],
            "firstSeenWord": r["first_seen_word"],
            "firstSeen": r["first_seen"],
            "completedDate": r["completed_date"],
            "tags": tags_by_book.get(r["book_id"], []),
            "prevRead": p["read_count"] if p else None,
            "delta": delta,
            "deltaPct": delta_pct,
            "prevRank": p["rank_pos"] if p else None,
            "rankChange": rank_change,
            "isNew": is_new,
        }
        books.append(b)

    books.sort(key=lambda x: -x["readCount"])

    # ---------------- 分类汇总 ----------------
    cats: dict[tuple, dict] = {}
    for b in books:
        key = (b["channel"], b["categoryId"])
        c = cats.setdefault(
            key,
            {
                "channel": b["channel"],
                "channelName": CHANNEL_NAMES.get(b["channel"], b["channel"]),
                "categoryId": b["categoryId"],
                "categoryName": b["categoryName"],
                "count": 0,
                "newCount": 0,
                "readTotal": 0,
                "deltaTotal": 0,
                "growthCount": 0,
                "listedNow": 0,
                "topBook": None,
                "topDelta": None,
                "_tagStats": defaultdict(lambda: {"count": 0, "readTotal": 0, "deltaTotal": 0, "newCount": 0}),
            },
        )
        c["count"] += 1
        c["readTotal"] += b["readCount"]
        if b["rankType"] == "new":
            c["newCount"] += 1
        if b["isNew"]:
            c["listedNow"] += 1
        if b["delta"] is not None:
            c["deltaTotal"] += b["delta"]
            if b["delta"] > 0:
                c["growthCount"] += 1
            if c["topDelta"] is None or b["delta"] > c["topDelta"]["delta"]:
                c["topDelta"] = {"id": b["id"], "title": b["title"], "delta": b["delta"]}
        if c["topBook"] is None or b["readCount"] > c["topBook"]["readCount"]:
            c["topBook"] = {"id": b["id"], "title": b["title"], "readCount": b["readCount"]}
        for t in b["tags"]:
            ts = c["_tagStats"][t]
            ts["count"] += 1
            ts["readTotal"] += b["readCount"]
            ts["deltaTotal"] += b["delta"] or 0
            ts["newCount"] += 1 if b["isNew"] else 0

    categories = []
    for key, c in cats.items():
        tag_stats = c.pop("_tagStats")
        top_tags = sorted(
            [(n, v) for n, v in tag_stats.items() if v["count"] >= 3 and v["readTotal"] >= 1_000_000],
            key=lambda kv: -kv[1]["readTotal"],
        )[:6]
        c["avgRead"] = int(c["readTotal"] / c["count"]) if c["count"] else 0
        c["topTags"] = [{"name": n, "count": v["count"], "readTotal": v["readTotal"], "deltaTotal": v["deltaTotal"]} for n, v in top_tags]
        c["history"] = cat_hist.get(key, [])
        categories.append(c)
    categories.sort(key=lambda c: (c["channel"] != "male", -c["readTotal"]))

    # ---------------- 标签大盘 ----------------
    # 冷门标签过滤：本数 < 5 或 在读合计 < 300 万的标签不单独列出，避免页面冗余
    TAG_MIN_COUNT, TAG_MIN_READ = 5, 3_000_000

    def build_tag_entries(channel: str | None):
        stat = defaultdict(lambda: {"count": 0, "readTotal": 0, "deltaTotal": 0, "growthCount": 0, "newCount": 0,
                                    "hist": defaultdict(lambda: [0, 0]), "books": []})
        for b in books:
            if channel and b["channel"] != channel:
                continue
            for t in b["tags"]:
                s = stat[t]
                s["count"] += 1
                s["readTotal"] += b["readCount"]
                s["books"].append(b)
                if b["delta"] is not None:
                    s["deltaTotal"] += b["delta"]
                    if b["delta"] > 0:
                        s["growthCount"] += 1
                if b["isNew"]:
                    s["newCount"] += 1
                for d, rc in hist.get(b["id"], []):
                    s["hist"][d][0] += rc
                    s["hist"][d][1] += 1
        out = []
        for t, s in stat.items():
            bs = s["books"]
            top = sorted(bs, key=lambda x: -x["readCount"])[:3]
            top_delta = sorted([x for x in bs if x["delta"] is not None], key=lambda x: -(x["delta"] or 0))[:1]
            top_new = sorted([x for x in bs if x["isNew"]], key=lambda x: -x["readCount"])[:1]
            hist_list = [[d, v[0], v[1]] for d, v in sorted(s["hist"].items())]
            main_cnt = sum(1 for x in bs if x["tags"] and x["tags"][0] == t)
            out.append(
                {
                    "name": t,
                    "channel": channel or "all",
                    "desc": tag_desc.get(t, ""),
                    "count": s["count"],
                    "readTotal": s["readTotal"],
                    "avgRead": int(s["readTotal"] / s["count"]) if s["count"] else 0,
                    "deltaTotal": s["deltaTotal"] if prev else None,
                    "growthCount": s["growthCount"] if prev else None,
                    "newCount": s["newCount"],
                    "mainCount": main_cnt,
                    "history": hist_list,
                    "topBooks": [{"id": x["id"], "title": x["title"], "readCount": x["readCount"], "delta": x["delta"]} for x in top],
                    "topDelta": ({"id": top_delta[0]["id"], "title": top_delta[0]["title"], "delta": top_delta[0]["delta"]} if top_delta else None),
                    "topNew": ({"id": top_new[0]["id"], "title": top_new[0]["title"], "readCount": top_new[0]["readCount"]} if top_new else None),
                }
            )
        out.sort(key=lambda x: -x["readTotal"])
        kept = [x for x in out if x["count"] >= TAG_MIN_COUNT and x["readTotal"] >= TAG_MIN_READ]
        return kept, len(out) - len(kept)

    tag_all, hidden_all = build_tag_entries(None)
    tag_male, hidden_male = build_tag_entries("male")
    tag_female, hidden_female = build_tag_entries("female")
    tags_payload = {
        "generatedAt": latest,
        "taggedBooks": sum(1 for b in books if b["tags"]),
        "totalBooks": len(books),
        "filter": {
            "minCount": TAG_MIN_COUNT,
            "minRead": TAG_MIN_READ,
            "hidden": {"all": hidden_all, "male": hidden_male, "female": hidden_female},
        },
        "all": tag_all,
        "male": tag_male,
        "female": tag_female,
    }

    now = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    meta = {
        "statDate": latest,
        "prevDate": prev,
        "spanDays": span_days,
        "fetchedAt": now,
        "minReads": MIN_READS,
        "totalBooks": len(books),
        "maleCount": sum(1 for b in books if b["channel"] == "male"),
        "femaleCount": sum(1 for b in books if b["channel"] == "female"),
        "newCount": sum(1 for b in books if b["rankType"] == "new"),
        "readCount": sum(1 for b in books if b["rankType"] == "read"),
        "categoryCount": len(categories),
        "totalRead": sum(b["readCount"] for b in books),
        "taggedBooks": tags_payload["taggedBooks"],
        "tagCount": len(tag_all),
        "tagHidden": hidden_all,
        "hasDelta": prev is not None,
        "eventsCount": len(events),
        "dates": keep_dates,
    }

    def dump(name, obj):
        with open(os.path.join(WEB_DATA, name), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))

    dump("meta.json", {"meta": meta, "categories": categories})
    dump("books-male.json", [b for b in books if b["channel"] == "male"])
    dump("books-female.json", [b for b in books if b["channel"] == "female"])
    dump("events.json", events)
    dump("tags.json", tags_payload)
    dump("history.json", hist)
    dump("multi.json", multi)

    for stale in ("latest.json", "details.json", "dates.json"):
        p = os.path.join(WEB_DATA, stale)
        if os.path.exists(p):
            os.remove(p)

    print(
        f"[build] 统计日 {latest} | 基准日 {prev} | 作品 {len(books)} | 分类 {len(categories)} | "
        f"有标签作品 {tags_payload['taggedBooks']} / 标签 {len(tag_all)} | 事件 {len(events)} | 有涨幅={prev is not None}"
    )
    if multi:
        qd = multi.get("qidian", {})
        qm = multi.get("qimao", {})
        hot = multi.get("hot", {})
        print(
            f"[build] 渠道榜 | 起点 {len(qd.get('boards', []))} 榜 {qd.get('statDate')} | "
            f"七猫 {sum(1 for b in qm.get('boards', []) if b['items'])}/{len(qm.get('boards', []))} 榜有数据 {qm.get('statDate')} | "
            f"热搜 {len(hot.get('platforms', []))} 平台 {hot.get('statDate')}"
        )


if __name__ == "__main__":
    main()
