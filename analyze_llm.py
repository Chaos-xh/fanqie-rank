# -*- coding: utf-8 -*-
"""AI 深度分析（方案 A：GitHub Actions 批处理，OpenAI 兼容接口）。

读取当日头部作品的公开书名 + 简介，批量发给大模型，产出：
  - 套路分类（style）
  - 一句话卖点（summary）
  - 目标读者（audience）
  - 钩子 / 热梗词（hooks）
写入 web/data/llm.json，随 GitHub Pages 一起发布。

密钥与配置（全部走环境变量，绝不写进网页或代码）：
  LLM_API_KEY        必需；没有配置时脚本安全跳过，不报错、不花钱
  LLM_BASE_URL       默认 https://api.deepseek.com/v1（OpenAI 兼容，可换通义/Kimi/智谱/硅基流动等）
  LLM_MODEL          默认 deepseek-chat
  LLM_MAX_PER_CHANNEL 每个频道分析多少本头部作品，默认 30（男频 30 + 女频 30 = 60 本）
  LLM_BATCH          每批一次请求多少本，默认 10
  LLM_TIMEOUT        单次请求超时秒数，默认 60

缓存：data/llm_cache.json 按 book_id + 简介哈希缓存结果，已分析过的书不会重复调用，
所以只有新书 / 简介变更时才花钱，长期几乎零成本。

用法：
  python analyze_llm.py
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("FANQIE_DB") or os.path.join(ROOT, "data", "fanqie.db")
WEB_DATA = os.environ.get("FANQIE_OUT") or os.path.join(ROOT, "web", "data")
CACHE_PATH = os.path.join(os.path.dirname(DB_PATH), "llm_cache.json")

API_KEY = (os.environ.get("LLM_API_KEY") or "").strip()
BASE_URL = (os.environ.get("LLM_BASE_URL") or "https://api.deepseek.com/v1").rstrip("/")
MODEL = os.environ.get("LLM_MODEL") or "deepseek-chat"
MAX_PER_CHANNEL = max(1, int(os.environ.get("LLM_MAX_PER_CHANNEL") or "30"))
BATCH = max(1, int(os.environ.get("LLM_BATCH") or "10"))
TIMEOUT = max(10, int(os.environ.get("LLM_TIMEOUT") or "60"))

STYLE_HINT = "开局冲突、重生复仇、系统金手指、情感拉扯、悬疑钩子、末世求生、种田经营、爽点打脸、修炼升级、宏大设定、沙雕反差、其他"


def now_cn() -> str:
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")


def h(text: str) -> str:
    return hashlib.md5((text or "").encode("utf-8")).hexdigest()[:12]


def load_cache() -> dict:
    try:
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cache(cache: dict):
    try:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        with open(CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
    except Exception as e:
        print("[llm] 缓存保存失败：", e)


def parse_json_array(text: str) -> list:
    """从模型回复里稳健提取 JSON 数组。"""
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I).strip()
    i, j = text.find("["), text.rfind("]")
    if i < 0 or j <= i:
        return []
    try:
        obj = json.loads(text[i:j + 1])
        return obj if isinstance(obj, list) else []
    except Exception:
        return []


def call_llm(batch: list[dict]) -> list[dict]:
    """把一个批次的书发给大模型，返回解析后的结果列表。"""
    items = [{"id": b["id"], "title": b["title"], "abstract": b["abstract"][:400]} for b in batch]
    system = (
        "你是网文编辑与数据分析师。根据每本书的公开书名与简介，输出严格 JSON 数组（不要任何额外文字），"
        "每个元素对应输入的一本书，字段：\n"
        '  "id": 原样返回输入的 id（字符串）\n'
        f'  "style": 从这些套路类型中选一个最贴切的：{STYLE_HINT}\n'
        '  "summary": 一句话卖点（不超过 30 字，概括这本书最吸引人的点）\n'
        '  "audience": 目标读者（如 "男频爽文读者" / "喜欢甜宠的女频读者"，不超过 20 字）\n'
        '  "hooks": 2~3 个简介里的核心钩子或热梗词（字符串数组）\n'
        "只依据给定文本判断，不要编造剧情。若某本信息不足，style 填「其他」、summary 填「简介信息不足」。"
    )
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(items, ensure_ascii=False)},
        ],
        "temperature": 0.2,
        "max_tokens": 1800,
    }
    req = urllib.request.Request(
        BASE_URL + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + API_KEY,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        body = json.loads(resp.read().decode("utf-8", "ignore"))
    content = body["choices"][0]["message"]["content"]
    return parse_json_array(content)


def write_placeholder(reason: str):
    """没有 Key 或尚无任何结果时，写一个未启用占位，避免前端 404。"""
    path = os.path.join(WEB_DATA, "llm.json")
    os.makedirs(WEB_DATA, exist_ok=True)
    if os.path.exists(path):
        try:
            existing = json.load(open(path, "r", encoding="utf-8"))
            if existing.get("enabled") and existing.get("items"):
                print("[llm] 保留已有 AI 分析结果：", reason)
                return
        except Exception:
            pass
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"enabled": False, "reason": reason, "generatedAt": now_cn(), "items": []}, f, ensure_ascii=False, separators=(",", ":"))
    print("[llm] 已写未启用占位：", reason)


def main():
    if not API_KEY:
        write_placeholder("未配置 LLM_API_KEY")
        return
    conn = sqlite3.connect(DB_PATH)
    latest = conn.execute("SELECT MAX(stat_date) FROM snapshots").fetchone()[0]
    rows = conn.execute(
        """
        SELECT b.book_id, b.title, b.author, b.abstract, b.channel, b.category_name, s.read_count, b.word_number, b.cover
        FROM snapshots s JOIN books b ON b.book_id = s.book_id
        WHERE s.stat_date = ? AND b.abstract IS NOT NULL AND b.abstract != ''
        ORDER BY s.read_count DESC
        """,
        (latest,),
    ).fetchall()
    conn.close()

    # 每个频道各取在读最高的前 N 本
    picked, seen = [], {"male": 0, "female": 0}
    for r in rows:
        ch = r[4]
        if ch not in seen or seen[ch] >= MAX_PER_CHANNEL:
            continue
        seen[ch] += 1
        picked.append({
            "id": r[0], "title": r[1] or "", "author": r[2] or "", "abstract": r[3] or "",
            "channel": ch, "categoryName": r[5] or "", "readCount": int(r[6] or 0),
            "wordNumber": int(r[7] or 0), "cover": r[8] or "",
        })
    if not picked:
        write_placeholder("没有可分析的简介")
        return

    cache = load_cache()
    todo, results = [], {}
    for b in picked:
        key = h(b["id"] + "|" + b["abstract"])
        rec = cache.get(b["id"])
        if rec and rec.get("h") == key:
            results[b["id"]] = rec
        else:
            todo.append(b)
    print(f"[llm] 统计日 {latest} | 选取 {len(picked)} 本 | 缓存命中 {len(results)} | 待分析 {len(todo)}")

    by_id = {b["id"]: b for b in picked}
    failed = 0
    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        try:
            arr = call_llm(batch)
            got = {str(x.get("id")): x for x in arr if isinstance(x, dict) and x.get("id") is not None}
            for b in batch:
                x = got.get(b["id"])
                if not x:
                    failed += 1
                    continue
                rec = {
                    "h": h(b["id"] + "|" + b["abstract"]),
                    "style": str(x.get("style") or "其他")[:24],
                    "summary": str(x.get("summary") or "")[:60],
                    "audience": str(x.get("audience") or "")[:30],
                    "hooks": [str(w)[:20] for w in (x.get("hooks") or [])[:4]],
                }
                results[b["id"]] = rec
                cache[b["id"]] = rec
            save_cache(cache)
            print(f"[llm] 批次 {i // BATCH + 1}/{(len(todo) + BATCH - 1) // BATCH} 完成，命中 {len(got)}/{len(batch)}")
        except Exception as e:
            failed += len(batch)
            print(f"[llm] 批次 {i // BATCH + 1} 失败（保留已有结果）：", e)
            # 额度不足 / 网络异常时停止继续请求，避免浪费
            if isinstance(e, urllib.error.HTTPError) and e.code in (401, 402, 403, 429):
                break
            time.sleep(1)

    items = []
    for b in picked:
        rec = results.get(b["id"])
        if not rec:
            continue
        items.append({
            "id": b["id"], "title": b["title"], "author": b["author"], "channel": b["channel"],
            "categoryName": b["categoryName"], "readCount": b["readCount"], "wordNumber": b["wordNumber"],
            "cover": b["cover"], "statDate": latest,
            "style": rec["style"], "summary": rec["summary"], "audience": rec["audience"], "hooks": rec["hooks"],
        })
    if not items:
        write_placeholder(f"本次未获得任何分析结果（失败 {failed} 本）")
        return

    # 按套路汇总
    styles: dict[str, dict] = {}
    for it in items:
        s = styles.setdefault(it["style"], {"style": it["style"], "count": 0, "readTotal": 0, "male": 0, "female": 0, "examples": []})
        s["count"] += 1
        s["readTotal"] += it["readCount"]
        s["male" if it["channel"] == "male" else "female"] += 1
        if len(s["examples"]) < 3:
            s["examples"].append({"id": it["id"], "title": it["title"], "readCount": it["readCount"]})
    style_list = []
    for s in styles.values():
        s["avgRead"] = int(s["readTotal"] / s["count"]) if s["count"] else 0
        s.pop("readTotal", None)
        style_list.append(s)
    style_list.sort(key=lambda x: -x["count"])

    out = {
        "enabled": True,
        "generatedAt": now_cn(),
        "statDate": latest,
        "model": MODEL,
        "totalPicked": len(picked),
        "analyzed": len(items),
        "failed": failed,
        "styles": style_list,
        "items": items,
    }
    path = os.path.join(WEB_DATA, "llm.json")
    os.makedirs(WEB_DATA, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"[llm] 完成：分析 {len(items)} 本 | 套路 {len(style_list)} 类 | 失败 {failed} | 输出 {path}")


if __name__ == "__main__":
    main()
