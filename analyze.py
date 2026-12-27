# -*- coding: utf-8 -*-
"""书名 / 简介 / 标签文本分析（不依赖第三方分词库）。

输出 web/data/words.json（全部 / 男频 / 女频 三套）：
  channels          各频道作品数、平均在读
  title[ch]         书名热词、冒号前缀、写法特征、长度分布、15 字规则、网感榜
  abstract[ch]      简介热词、写法特征、长度分布、平均长度
  memes[ch]         热梗 / 网感词扫描（内置词库）
  trends[ch]        周 / 月 书名、简介热词的上升 / 下降自动发现（对比周期基准快照）
  periods           周 / 月基准日与天数

同时把当日高频词频写入 SQLite 表 word_daily（供以后精确回溯趋势）。

用法：
    python analyze.py
环境变量：FANQIE_DB、FANQIE_OUT（同 build.py）
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("FANQIE_DB") or os.path.join(ROOT, "data", "fanqie.db")
WEB_DATA = os.environ.get("FANQIE_OUT") or os.path.join(ROOT, "web", "data")

MIN_COUNT = 3
TITLE_LIMIT = 15  # 番茄书名上限：含标点不超过 15 个字

# 分词用的分隔符（书名 / 简介里的标点）
SEP_RE = re.compile(r"[\s：:，,。\.！!？?、；;·—\-…~～《》〈〉“”\"'‘’（）()【】\[\]「」『』/\\|+*#@&%^_=<>]+")

# 出现在 n-gram 里就丢弃的虚词字符（的/了/着/过…）
PARTICLE_CHARS = set("的了着过吗呢吧啊呀哦嗯啦嘛么之乎者也矣焉哉")

STOPWORDS = set(
    """
    我的 你的 他的 她的 它的 我们 你们 他们 她们 它们 咱们 自己 别人 大家 这个 那个 哪个 这些 那些 这里 那里 这样 那样
    一个 一本 一位 一名 一只 一条 一张 一场 一次 一天 一年 一月 一日 一点 一些 一下 一切 一直 一起 一样 一边 一般 一定 一旦
    不是 不能 不会 不要 不过 不能 不想 不敢 不知 不用 不行 没有 没事 没想 可以 可能 可是 可是 已经 已经 什么 怎么 怎样 为什么
    就是 就是 还是 还有 只是 只有 只要 但是 但 因为 所以 然后 而且 并且 或者 以及 之后 之前 以后 以前 时候 起来 出来 下来 下来
    过来 上来 进去 出去 回去 突然 竟然 居然 发现 看到 知道 觉得 开始 终于 于是 接着 随后 此时 这时 那时 同时 甚至 无论 不管
    除了 由于 为了 通过 根据 按照 关于 对于 作为 成为 变成 变得 让人 令人 使人 能够 应该 必须 需要 想要 希望 决定 准备 打算
    继续 停止 结束 完成 出现 发生 存在 属于 拥有 获得 得到 失去 找到 寻找 等待 面对 解决 处理 利用 使用 帮助 保护 拯救 征服
    统治 建立 创造 毁灭 破坏 攻击 战斗 对抗 逃跑 追逐 隐藏 伪装 暴露 揭示 意识到 明白 理解 相信 怀疑 担心 害怕 恐惧 愤怒 生气
    高兴 开心 快乐 悲伤 难过 伤心 痛苦 绝望 震惊 惊讶 好奇 兴奋 激动 紧张 放松 安心 满意 失望 后悔 遗憾 嫉妒 羡慕 喜欢 讨厌
    生活 世界 故事 事情 东西 问题 时候 地方 方式 方法 结果 原因 情况 时间 现在 今天 明天 昨天 今年 去年 明年 当年 后来 原来
    所有 每天 每周 每月 每年 很多 许多 不少 一些 不少 更多 最多 最好 最大 最小 最高 最低 第一 第二 第三 之一 之间 之中 之内
    以外 以上 以下 左右 前后 上下 里面 外面 上面 下面 前面 后面 中间 旁边 附近 到处 处处 随时 及时 有时 平时 往常 向来 从来
    刚刚 刚才 马上 立刻 立即 很快 渐渐 慢慢 轻轻 悄悄 默默 静静 匆匆 缓缓 偷偷 独自 亲自 互相 彼此 共同 一起 一同 一齐
    直到 以为 想到 意外 直接 从此 最后 有人 有一 是一 是个 这一 在这 人都 都是 刚出 辈子 评分 得知 原来 本来 原本 居然 竟然
    甚至 简直 仿佛 好像 似乎 如同 犹如 一般 一样 这种 那种 哪种 各种 各类 所有 全部 整个 整整 足足 仅仅 只是 只有 只是
    只能 这是 个人 所有人 手指 个世界 是我 年后 一世 睁眼 醒来 男人 果断 十年 唯一 穿越到 多女 穿到 得到 成为 无法 越到 万人 万人迷 万人嫌
    """.split()
)

# 网感 / 情绪 / 题材词（用于标题打分与网感词统计）
MEME_WORDS = [
    "开局", "重生", "穿越", "穿书", "快穿", "系统", "签到", "无敌", "最强", "满级", "隐藏", "反派", "恶毒", "炮灰",
    "女配", "路人", "白月光", "替身", "前女友", "前男友", "前任", "相亲", "老板", "打工人", "咸鱼", "躺平", "摸鱼",
    "带娃", "奶爸", "团宠", "萌宝", "继承", "首富", "神豪", "马甲", "大佬", "师尊", "师妹", "师娘", "师姐", "师弟",
    "徒弟", "直播", "弹幕", "热搜", "全网", "综艺", "恋综", "娱乐圈", "末世", "末日", "丧尸", "囤货", "安全屋", "天灾",
    "异能", "觉醒", "天赋", "抽奖", "模拟", "推演", "副本", "规则", "怪谈", "诡异", "天幕", "国运", "年代", "七零",
    "八零", "知青", "下乡", "赶山", "赶海", "种田", "神医", "透视", "鉴宝", "古玩", "风水", "玄学", "修仙", "炼丹",
    "御兽", "剑修", "高武", "都市", "脑洞", "西幻", "洪荒", "封神", "三国", "西游", "克苏鲁", "赛博", "机甲", "星际",
    "爽", "疯", "麻了", "慌", "哭了", "笑死", "崩", "炸", "裂", "卷", "苟", "肝", "氪", "摆烂", "破防", "离谱",
    "不对劲", "社死", "整活", "逆袭", "打脸", "掉马", "曝光", "震惊", "救命", "求求", "完了", "坏了", "反了", "退婚",
    "离婚", "断亲", "分家", "赶出", "开除", "失业", "被裁", "高考", "大学", "退休", "养老", "长寿", "不科学", "正经",
]

# 热梗 / 网文套路词库（分类扫描书名 + 简介；可继续往下加词）
MEME_DICT = [
    ("穿越 / 重生", ["重生", "穿越", "穿书", "快穿", "魂穿", "转生", "回到过去", "重生后", "回到", "穿成", "穿进", "重回", "再活一次", "回到当年", "重来一次", "带记忆", "前世"]),
    ("系统 / 金手指", ["系统", "签到", "打卡", "抽奖", "模拟器", "面板", "外挂", "金手指", "天赋", "觉醒", "异能", "空间", "灵泉", "神级", "满级", "绑定", "任务", "奖励", "兑换", "商城", "属性点", "无敌", "一键", " fork", "读档", "复活", " editing", "buff", "芯片"]),
    ("女频情感", ["先婚后爱", "追妻火葬场", "追夫火葬场", "白月光", "替身", "真假千金", "带球跑", "团宠", "马甲", "双强", "大女主", "甜宠", "暗恋", "闪婚", "离婚", "退婚", "断亲", "豪门", "真假少爷", "萌宝", "奶爸", "后妈", "青梅竹马", "破镜重圆", "契约婚姻", "隐婚", "娇妻", "病娇", "omen", "孕", "带崽", "单亲", "前夫", "前妻", "渣男", "渣女", "醋", "心动", "沦陷", "偏执", "占有欲", "救命恩人", "抱养", "认亲"]),
    ("男频爽文", ["无敌", "最强", "神豪", "首富", "逆袭", "打脸", "扮猪吃虎", "开局", "高武", "修仙", "炼丹", "御兽", "剑修", "洪荒", "封神", "三国", "西游", "克苏鲁", "规则怪谈", "无限流", "末世", "末日", "丧尸", "囤货", "天灾", "国运", "天幕", "反派", "炮灰", "师尊", "师妹", "师姐", "横推", "碾压", "吊打", "一拳", "秒杀", "举世", "全服", "登顶", "称霸", "归来", "隐藏身份", "大佬", "跪", "求饶", "退婚", "当众"]),
    ("都市 / 年代", ["都市", "职场", "打工人", "老板", "相亲", "年代", "七零", "八零", "九零", "知青", "下乡", "赶山", "赶海", "种田", "神医", "透视", "鉴宝", "古玩", "风水", "玄学", "直播", "弹幕", "热搜", "全网", "综艺", "娱乐圈", "恋综", "高考", "公务员", "创业", "买房", "拆迁", "系统", "神医", "赘婿", "上门女婿", "倒插门", "兵王", "特种兵", "保镖", "司机", "神偷", "赌石", "收藏"]),
    ("热梗 / 网感", ["摆烂", "躺平", "摸鱼", "破防", "发疯", "抽象", "整活", "偷感", "班味", "松弛感", "吗喽", "显眼包", "社死", "离谱", "不对劲", "笑死", "救命", "求求", "完了", "坏了", "反了", "已读乱回", "纯爱战神", "恋爱脑", "精神状态", "泰裤辣", "遥遥领先", "老六", "小孩哥", "小孩姐", "公主请", "内卷", "麻了", "哭了", "裂开", "炸了", "慌得一批", "颠", "疯批", "尊嘟假嘟", "泰裤辣", " City不City", "糊弄学", "脆皮", "淡人", "浓人", "窝囊", "受气包", "发癫", "硬控", "拿捏", "拿捏了", "白给", "血亏", "赢麻", "真香", "打工人", "尊贵", "电子榨菜", "搭子", "显眼", "纯恨", "其貌不扬", "老实人", "反骨", "显眼包", "大冤种", "冤种", "纯爱", "发疯文学"]),
    ("玄幻 / 科幻", ["西幻", "脑洞", "赛博", "机甲", "星际", "诡异", "怪谈", "副本", "灵气复苏", "诡异复苏", "神话", "仙侠", "武侠", "魔法", "异世界", "修真", "练气", "筑基", "金丹", "元婴", "化神", "渡劫", "飞升", "剑圣", "魔王", "勇者", "精灵", "龙族", "丧尸", "废土", "星舰", "联邦", "文明", "纪元", "高维", "克苏鲁", "旧日", "邪神"]),
    ("悬疑 / 脑洞", ["悬疑", "推理", "密室", "凶手", "真相", "反转", "惊悚", "恐怖", "灵异", "rule", "规则", "怪谈", "逃生", "存活", "活下去", "不要", "禁止", "违禁", "调查", "失踪", "连环", "案发现场", " detective", "剧本杀", "无限流", "闯关", "的要求", "存活率", "死亡"]),
]
# 去掉误入的英文碎片与空白
MEME_DICT = [(c, [w.strip() for w in ws if w.strip() and not any(ord(ch) < 128 for ch in w)]) for c, ws in MEME_DICT]
MEME_CATEGORY: dict[str, str] = {}
for _cat, _ws in MEME_DICT:
    for _w in _ws:
        MEME_CATEGORY.setdefault(_w, _cat)

# 简介「套路 / 叙事风格」分类规则（基于关键词与句式的零成本规则版；不调用任何大模型）
# 每本简介可命中多个套路，展示时按命中词数取主套路，并支持按套路下钻看作品
ABSTRACT_STYLES = [
    ("opening", "开局冲突型", "一上来就抛危机/转折，用强冲突开场抓人",
     ["开局", "一睁眼", "睁眼", "醒来", "一觉醒来", "刚", "就被", "直接被", "被迫", "被扔", "被丢", "坠", "死里逃生", "绝境", "醒来发现", "穿越成", "重生在", "一穿越", "一重生", "还没反应过来", "第一天"]),
    ("rebirth", "重生复仇型", "带前世记忆重来，主打打脸、清算与翻盘",
     ["重生", "前世", "上一世", "重来一次", "重回", "复仇", "报仇", "手撕", "清算", "血债", "后悔莫及", "前夫", "前妻", "渣男", "渣女", "白眼狼", "退婚", "悔婚", "上辈子", "重活", "再活一次"]),
    ("system", "系统金手指型", "绑定系统/面板/签到，靠外挂与任务推进",
     ["系统", "绑定", "签到", "面板", "任务", "奖励", "抽奖", "兑换", "商城", "金手指", "外挂", "属性", "积分", "打卡", "满级", "无敌", "一键", "外挂", "读档", "复活"]),
    ("romance", "情感拉扯型", "围绕婚恋、CP、白月光/替身等关系线展开",
     ["先婚后爱", "追妻", "追夫", "火葬场", "白月光", "替身", "暗恋", "心动", "沦陷", "甜宠", "宠溺", "偏执", "占有欲", "吃醋", "夫君", "娘子", "王爷", "总裁", "少爷", "夫人", "未婚夫", "未婚妻", "青梅竹马", "破镜重圆", "契约", "隐婚", "闪婚", "离婚", "谈恋爱", "喜欢上", "爱上了"]),
    ("suspense", "悬疑钩子型", "用问句、秘密、反常设定制造悬念与好奇",
     ["为什么", "究竟", "到底", "真相", "秘密", "竟然", "没想到", "失踪", "死了", "凶手", "诡异", "不对劲", "不要", "禁止", "规则", "怪谈", "存活", "活下去", "谁能", "没人知道", "背后", "？", "?"]),
    ("survival", "末世求生型", "末日/灾变下囤货、建安全屋、打怪求生",
     ["末世", "末日", "丧尸", "囤货", "物资", "安全屋", "天灾", "灾变", "冰封", "废土", "幸存者", "异能", "觉醒", "进化", "病毒的", "瘟疫", "饥荒", "极寒", "高温", "陨石", "建造", "庇护所"]),
    ("farming", "种田经营型", "经营、致富、年代日常与慢节奏建设",
     ["种田", "经营", "开店", "致富", "发家", "年代", "七零", "八零", "九零", "知青", "下乡", "赶山", "赶海", "供销社", "粮票", "灵田", "基建", "建设", "养鸡", "养猪", "摆摊", "小卖部", "承包", "拆迁", "盖房", "过日子"]),
    ("face", "爽点打脸型", "扮猪吃虎、马甲曝光、众人震惊的爽感结构",
     ["打脸", "扮猪吃虎", "马甲", "掉马", "震惊", "全城", "全网", "全场", "众人", "跪", "求饶", "碾压", "吊打", "横推", "一拳", "秒杀", "不屑", "看不起", "后悔", "悔不当初", "身份曝光", "原来他", "居然是"]),
    ("cultivation", "修炼升级型", "修仙炼丹、境界突破、宗门师徒体系",
     ["修仙", "修真", "炼丹", "筑基", "金丹", "元婴", "渡劫", "飞升", "灵根", "宗门", "师尊", "师姐", "师妹", "剑修", "武道", "高武", "境界", "突破", "血脉", "妖兽", "功法", "灵气", "丹药", "秘境"]),
    ("world", "宏大设定型", "以世界观、纪元、国运、群像铺陈为主",
     ["世界", "纪元", "文明", "国运", "天幕", "全球", "全民", "降临", "复苏", "神话", "神明", "旧日", "克苏鲁", "星海", "机甲", "星际", "联邦", "帝国", "历史", "王朝", "乱世", "诸侯", "众生", "人类"]),
    ("comedy", "沙雕反差型", "口语化、搞怪、反差与玩梗的轻松基调",
     ["搞笑", "沙雕", "反差", "离谱", "社死", "破防", "笑死", "整活", "发疯", "摆烂", "躺平", "咸鱼", "摸鱼", "不科学", "吐槽", "坑", "忽悠", "戏精", "戏精", "戏弄", "倒霉", "惨", "离大谱", "玩梗"]),
]
STYLE_KEYS = [s[0] for s in ABSTRACT_STYLES]
STYLE_LABELS = {s[0]: s[1] for s in ABSTRACT_STYLES}
STYLE_DESCS = {s[0]: s[2] for s in ABSTRACT_STYLES}
STYLE_WORDS = {s[0]: s[3] for s in ABSTRACT_STYLES}

QUESTION_WORDS = ["怎么", "为什么", "为何", "难道", "谁", "什么", "哪", "吗", "?", "？"]
CONTRAST_WORDS = ["却", "竟", "原来", "没想到", "结果", "偏偏", "反被", "居然", "竟然", "反而", "不料", "谁知", "但是", "但", "可是", "偏偏"]
SECOND_PERSON = ["你", "您"]
FIRST_PERSON = ["我", "咱", "朕", "本座", "老子"]
NUMBER_RE = re.compile(r"[0-9零二两三四五六七八九十百千万亿第]")
COLON_RE = re.compile(r"[：:]")


def now_cn() -> str:
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")


def ngrams(seg: str, nmin: int = 2, nmax: int = 4):
    L = len(seg)
    for n in range(nmin, nmax + 1):
        for i in range(0, L - n + 1):
            yield seg[i:i + n]


def valid_gram(g: str) -> bool:
    if g in STOPWORDS:
        return False
    if any(c in PARTICLE_CHARS for c in g):
        return False
    if re.fullmatch(r"[0-9a-zA-Z]+", g):
        return False
    if not re.fullmatch(r"[\u4e00-\u9fff]+", g):
        return False
    return True


def extract_counts(texts: list[str], nmin=2, nmax=4) -> dict[str, int]:
    """统计每个 n-gram 出现在多少条文本里（每本书只计一次）。"""
    cnt: dict[str, int] = defaultdict(int)
    for t in texts:
        seen = set()
        for seg in SEP_RE.split(t or ""):
            seg = seg.strip()
            if len(seg) < nmin:
                continue
            for g in ngrams(seg, nmin, nmax):
                if valid_gram(g):
                    seen.add(g)
        for g in seen:
            cnt[g] += 1
    return cnt


def maximal_filter(cnt: dict[str, int], ratio: float = 0.9) -> dict[str, int]:
    """去掉“被更长词完全覆盖”的短词：如 都市脑洞 出现 50 次时，都市(50) 只在没有更长词覆盖时保留。"""
    drop = set()
    for h, ch in cnt.items():
        lh = len(h)
        if lh < 3 or ch < MIN_COUNT:
            continue
        for lg in range(2, lh):
            for i in range(0, lh - lg + 1):
                g = h[i:i + lg]
                cg = cnt.get(g)
                if cg is not None and cg >= MIN_COUNT and ch >= cg * ratio:
                    drop.add(g)
    return {g: c for g, c in cnt.items() if g not in drop}


def med(vals: list[int]) -> int:
    if not vals:
        return 0
    s = sorted(vals)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) // 2


def has_any(text: str, words: list[str]) -> list[str]:
    return [w for w in words if w in text]


def build_word_entries(cnt, rows_by_word, overall_avg):
    out = []
    for w, c in cnt.items():
        books = rows_by_word.get(w, [])
        if not books:
            continue
        reads = [b["read"] for b in books]
        total = sum(reads)
        avg = total / len(reads) if reads else 0
        top = sorted(books, key=lambda b: -b["read"])[:3]
        out.append(
            {
                "w": w,
                "count": c,
                "readTotal": total,
                "avgRead": int(avg),
                "lift": round(avg / overall_avg, 2) if overall_avg else 0,
                "examples": [{"id": b["id"], "title": b["title"], "readCount": b["read"]} for b in top],
            }
        )
    return out


def len_bucket(n: int, buckets):
    for lo, hi, label in buckets:
        if lo <= n < hi:
            return label
    return buckets[-1][2]


# ---------------- 书名分析（单频道） ----------------
T_FEATURE_LABELS = [
    ("colon", "冒号结构（前半设定 + 后半钩子）"),
    ("question", "疑问 / 反问"),
    ("second", "第二人称（你 / 您）"),
    ("first", "第一人称（我 / 咱）"),
    ("contrast", "反转 / 反差词（却 / 竟 / 没想到…）"),
    ("number", "数字 / 量化词"),
    ("exclaim", "感叹号"),
    ("comma", "逗号分句"),
    ("meme", "命中网感 / 题材热词"),
]


def title_features(t: str):
    feats = []
    if COLON_RE.search(t):
        feats.append("colon")
    if has_any(t, QUESTION_WORDS):
        feats.append("question")
    if has_any(t, SECOND_PERSON):
        feats.append("second")
    if has_any(t, FIRST_PERSON):
        feats.append("first")
    if has_any(t, CONTRAST_WORDS):
        feats.append("contrast")
    if NUMBER_RE.search(t):
        feats.append("number")
    if "！" in t or "!" in t:
        feats.append("exclaim")
    if any(ch in t for ch in "，,"):
        feats.append("comma")
    if has_any(t, MEME_WORDS):
        feats.append("meme")
    return feats


def score_title(t: str):
    score = 0.0
    reasons = []
    feats = title_features(t)
    if "colon" in feats:
        score += 2
        reasons.append("冒号结构：设定+钩子")
    if "question" in feats:
        score += 2
        reasons.append("疑问/反问，勾人想知道答案")
    if "second" in feats:
        score += 1.5
        reasons.append("第二人称，像在跟你说话")
    if "first" in feats:
        score += 0.5
        reasons.append("第一人称代入")
    if "contrast" in feats:
        score += 2
        reasons.append("反转/反差：" + "、".join(has_any(t, CONTRAST_WORDS)[:2]))
    if "number" in feats:
        score += 1
        reasons.append("数字量化，具体可感")
    if "exclaim" in feats:
        score += 1
        reasons.append("感叹号带情绪")
    memes = has_any(t, MEME_WORDS)
    if memes:
        add = min(3.0, 1.5 * len(memes))
        score += add
        reasons.append("网感/题材词：" + "、".join(memes[:3]))
    if re.match(r"^(别|请|求|救命|完了|坏了|等等|我|你|让你|别人|全网|开局|重生|穿越|穿书|末日|末世)", t):
        score += 1
        reasons.append("口语化开场")
    L = len(t)
    if 8 <= L <= 18:
        score += 1
        reasons.append("长度 8-18 字，好记")
    elif L > 26:
        score -= 1
        reasons.append("偏长（>26 字）")
    return round(score, 1), reasons


def analyze_title(books_sub: list[dict], overall_avg: float):
    n = len(books_sub)
    titles = [b["title"] for b in books_sub]
    t_cnt_raw = extract_counts(titles, 2, 4)
    t_cnt = maximal_filter(t_cnt_raw)
    t_cnt = {w: c for w, c in t_cnt.items() if c >= MIN_COUNT}
    t_map: dict[str, list[dict]] = defaultdict(list)
    for b in books_sub:
        seen = set()
        for seg in SEP_RE.split(b["title"]):
            if len(seg) < 2:
                continue
            for g in ngrams(seg, 2, 4):
                if g in t_cnt:
                    seen.add(g)
        for g in seen:
            t_map[g].append(b)
    t_entries = build_word_entries(t_cnt, t_map, overall_avg)
    # 过滤冷门 / 低热度词：出现次数 ≥ 20 且 平均在读不低于大盘的 0.5 倍
    T_MIN_COUNT, T_MIN_LIFT = (20, 0.5) if n >= 5000 else (10, 0.5)
    t_kept = [x for x in t_entries if x["count"] >= T_MIN_COUNT and x["lift"] >= T_MIN_LIFT]
    title_hot_dropped = len(t_entries) - len(t_kept)
    title_hot = sorted(t_kept, key=lambda x: (-x["count"], -x["readTotal"]))[:40]
    title_hot_read = sorted(t_kept, key=lambda x: -x["readTotal"])[:40]

    # 冒号前缀
    prefix_stat: dict[str, list[int]] = defaultdict(list)
    prefix_books: dict[str, list[dict]] = defaultdict(list)
    for b in books_sub:
        parts = COLON_RE.split(b["title"], 1)
        if len(parts) == 2:
            pre = parts[0].strip()
            if 1 <= len(pre) <= 8:
                prefix_stat[pre].append(b["read"])
                prefix_books[pre].append(b)
    prefixes = []
    for p, reads in prefix_stat.items():
        if len(reads) < 3:
            continue
        avg = sum(reads) / len(reads)
        top = sorted(prefix_books[p], key=lambda b: -b["read"])[:2]
        prefixes.append(
            {"w": p, "count": len(reads), "avgRead": int(avg), "lift": round(avg / overall_avg, 2) if overall_avg else 0,
             "examples": [{"id": b["id"], "title": b["title"], "readCount": b["read"]} for b in top]}
        )
    P_MIN_COUNT = 10 if n >= 5000 else 6
    prefixes_all = [p for p in prefixes if p["count"] >= P_MIN_COUNT and p["lift"] >= 0.6]
    prefix_dropped = len(prefixes) - len(prefixes_all)
    prefixes_all.sort(key=lambda x: -x["count"])
    prefixes = prefixes_all[:20]

    # 写法特征
    feat_books: dict[str, list[dict]] = defaultdict(list)
    for b in books_sub:
        for f in title_features(b["title"]):
            feat_books[f].append(b)
    t_patterns = []
    for key, label in T_FEATURE_LABELS:
        bs = feat_books.get(key, [])
        reads = [b["read"] for b in bs]
        avg = sum(reads) / len(reads) if reads else 0
        t_patterns.append(
            {
                "key": key, "label": label, "count": len(bs),
                "share": round(len(bs) / n * 100, 1) if n else 0,
                "avgRead": int(avg), "medianRead": med(reads),
                "lift": round(avg / overall_avg, 2) if overall_avg else 0,
            }
        )

    # 长度分布（按 15 字上限细分；字数含标点）
    T_LEN = [(0, 9, "≤8 字"), (9, 12, "9-11 字"), (12, 16, "12-15 字"), (16, 999, "16 字以上")]
    t_len = defaultdict(list)
    for b in books_sub:
        t_len[len_bucket(len(b["title"]), T_LEN)].append(b["read"])
    t_len_dist = [{"label": lb, "count": len(v), "avgRead": int(sum(v) / len(v)) if v else 0}
                  for _, _, lb in T_LEN for v in [t_len.get(lb, [])]]

    # 15 字规则
    lens = [len(b["title"]) for b in books_sub]
    within = sum(1 for x in lens if x <= TITLE_LIMIT)
    over = sorted([b for b in books_sub if len(b["title"]) > TITLE_LIMIT],
                  key=lambda b: (-len(b["title"]), -b["read"]))
    length_rule = {
        "limit": TITLE_LIMIT,
        "total": n,
        "avgLen": round(sum(lens) / n, 1) if n else 0,
        "medianLen": med(lens),
        "withinCount": within,
        "withinShare": round(within / n * 100, 2) if n else 0,
        "overCount": len(over),
        "over": [{"id": b["id"], "title": b["title"], "author": b.get("author", ""), "len": len(b["title"]),
                  "readCount": b["read"], "channel": b.get("channel", "")} for b in over[:50]],
    }

    # 网感榜
    catchy = []
    for b in books_sub:
        if b["read"] < 20000:
            continue
        sc, rs = score_title(b["title"])
        if sc >= 5:
            catchy.append({"id": b["id"], "title": b["title"], "readCount": b["read"], "channel": b.get("channel", ""),
                           "categoryName": b.get("cat", ""), "score": sc, "reasons": rs})
    catchy_all_n = len(catchy)
    catchy = [x for x in catchy if x["score"] >= 8.5]
    catchy_dropped = catchy_all_n - len(catchy)
    catchy.sort(key=lambda x: (-x["score"], -x["readCount"]))
    catchy = catchy[:30]

    return {
        "totalBooks": n,
        "overallAvgRead": int(overall_avg),
        "hot": title_hot,
        "hotByRead": title_hot_read,
        "prefix": prefixes,
        "patterns": t_patterns,
        "lengthDist": t_len_dist,
        "lengthRule": length_rule,
        "catchy": catchy,
        "filters": {
            "titleHot": {"minCount": T_MIN_COUNT, "minLift": T_MIN_LIFT, "dropped": title_hot_dropped},
            "prefix": {"minCount": P_MIN_COUNT, "minLift": 0.6, "dropped": prefix_dropped},
            "catchy": {"minScore": 8.5, "dropped": catchy_dropped, "shown": len(catchy)},
        },
    }


# ---------------- 简介分析（单频道） ----------------
A_FEATURE_LABELS = [
    ("first", "第一人称（我）"),
    ("second", "出现“你 / 您”"),
    ("question", "含问句（？）"),
    ("dialogue", "含对话（引号）"),
    ("number", "含数字 / 量化"),
    ("exclaim", "含感叹号"),
]


def abs_features(a: str):
    feats = []
    if "我" in a:
        feats.append("first")
    if has_any(a, SECOND_PERSON):
        feats.append("second")
    if "？" in a or "?" in a:
        feats.append("question")
    if "“" in a or "”" in a or "「" in a:
        feats.append("dialogue")
    if NUMBER_RE.search(a):
        feats.append("number")
    if "！" in a or "!" in a:
        feats.append("exclaim")
    return feats


def analyze_abstract(books_sub: list[dict], overall_avg: float):
    n = len(books_sub)
    abstracts = [b["abstract"] for b in books_sub if b["abstract"]]
    a_cnt_raw = extract_counts(abstracts, 2, 4)
    a_cnt = maximal_filter(a_cnt_raw, ratio=0.85)
    A_MIN_COUNT = 300 if n >= 5000 else 120
    a_cnt = {w: c for w, c in a_cnt.items() if c >= max(MIN_COUNT, 8)}
    # 只保留前 250 个高频词再回填示例，控制耗时
    a_top_words = set(sorted(a_cnt, key=lambda w: -a_cnt[w])[:250])
    a_map: dict[str, list[dict]] = defaultdict(list)
    for b in books_sub:
        if not b["abstract"]:
            continue
        seen = set()
        for seg in SEP_RE.split(b["abstract"]):
            seg = seg.strip()
            if len(seg) < 2:
                continue
            for g in ngrams(seg, 2, 4):
                if g in a_top_words:
                    seen.add(g)
        for g in seen:
            a_map[g].append(b)
    a_entries = build_word_entries({w: a_cnt[w] for w in a_top_words}, a_map, overall_avg)
    A_MIN_LIFT = 0.7
    a_kept = [x for x in a_entries if x["count"] >= A_MIN_COUNT and x["lift"] >= A_MIN_LIFT]
    abstract_hot_dropped = len(a_entries) - len(a_kept)
    abstract_hot = sorted(a_kept, key=lambda x: (-x["count"], -x["readTotal"]))[:40]

    af_books: dict[str, list[dict]] = defaultdict(list)
    for b in books_sub:
        if not b["abstract"]:
            continue
        for f in abs_features(b["abstract"]):
            af_books[f].append(b)
    a_patterns = []
    for key, label in A_FEATURE_LABELS:
        bs = af_books.get(key, [])
        reads = [b["read"] for b in bs]
        avg = sum(reads) / len(reads) if reads else 0
        a_patterns.append(
            {"key": key, "label": label, "count": len(bs),
             "share": round(len(bs) / len(abstracts) * 100, 1) if abstracts else 0,
             "avgRead": int(avg), "medianRead": med(reads),
             "lift": round(avg / overall_avg, 2) if overall_avg else 0}
        )
    A_LEN = [(0, 80, "80 字以内"), (80, 120, "80-119 字"), (120, 160, "120-159 字"), (160, 220, "160-219 字"), (220, 9999, "220 字以上")]
    a_len = defaultdict(list)
    for b in books_sub:
        if b["abstract"]:
            a_len[len_bucket(len(b["abstract"]), A_LEN)].append(b["read"])
    a_len_dist = [{"label": lb, "count": len(v), "avgRead": int(sum(v) / len(v)) if v else 0}
                  for _, _, lb in A_LEN for v in [a_len.get(lb, [])]]

    return {
        "totalBooks": n,
        "abstractBooks": len(abstracts),
        "overallAvgRead": int(overall_avg),
        "hot": abstract_hot,
        "patterns": a_patterns,
        "lengthDist": a_len_dist,
        "avgLen": int(sum(len(b["abstract"]) for b in books_sub if b["abstract"]) / max(1, len(abstracts))),
        "filters": {
            "abstractHot": {"minCount": A_MIN_COUNT, "minLift": A_MIN_LIFT, "dropped": abstract_hot_dropped},
        },
    }


# ---------------- 热梗 / 网感词扫描 ----------------
def analyze_memes(books_sub: list[dict], overall_avg: float, with_channel_counts: bool = False):
    stats = {w: {"title": 0, "abs": 0, "count": 0, "read": 0, "books": [], "male": 0, "female": 0}
             for w in MEME_CATEGORY}
    for b in books_sub:
        t = b["title"] or ""
        a = b["abstract"] or ""
        ch = b.get("channel")
        for w, st in stats.items():
            in_t = w in t
            in_a = w in a
            if not (in_t or in_a):
                continue
            if in_t:
                st["title"] += 1
            if in_a:
                st["abs"] += 1
            st["count"] += 1
            st["read"] += b["read"]
            if ch == "male":
                st["male"] += 1
            elif ch == "female":
                st["female"] += 1
            st["books"].append(b)
    out = []
    for w, st in stats.items():
        if st["count"] < 5:
            continue
        avg = st["read"] / st["count"] if st["count"] else 0
        top = sorted(st["books"], key=lambda x: -x["read"])[:3]
        item = {
            "w": w,
            "cat": MEME_CATEGORY[w],
            "titleCount": st["title"],
            "abstractCount": st["abs"],
            "count": st["count"],
            "share": round(st["count"] / len(books_sub) * 100, 1) if books_sub else 0,
            "readTotal": st["read"],
            "avgRead": int(avg),
            "lift": round(avg / overall_avg, 2) if overall_avg else 0,
            "examples": [{"id": b["id"], "title": b["title"], "readCount": b["read"]} for b in top],
        }
        if with_channel_counts:
            item["maleCount"] = st["male"]
            item["femaleCount"] = st["female"]
        out.append(item)
    out.sort(key=lambda x: (-x["count"], -x["readTotal"]))
    return out[:40]


# ---------------- 简介套路分类 + 下钻索引 ----------------
def book_style_hits(text: str) -> dict[str, list[str]]:
    """返回 {styleKey: [命中的词]}，基于规则词库（零成本，不调用大模型）。"""
    hits: dict[str, list[str]] = {}
    for key, _label, _desc, words in ABSTRACT_STYLES:
        m = [w for w in words if w in text]
        if m:
            hits[key] = m
    return hits


def analyze_styles(books_sub: list[dict], overall_avg: float):
    """按套路汇总作品数、在读表现、男女频分布与代表作品。"""
    stat: dict[str, dict] = {k: {"books": [], "words": defaultdict(int)} for k in STYLE_KEYS}
    for b in books_sub:
        text = (b["title"] or "") + " " + (b["abstract"] or "")
        hits = book_style_hits(text)
        for key, ws in hits.items():
            s = stat[key]
            s["books"].append(b)
            for w in ws:
                s["words"][w] += 1
    out = []
    n = len(books_sub)
    for key, label, desc, _words in ABSTRACT_STYLES:
        s = stat[key]
        bs = s["books"]
        reads = [x["read"] for x in bs]
        avg = sum(reads) / len(reads) if reads else 0
        male = sum(1 for x in bs if x.get("channel") == "male")
        female = sum(1 for x in bs if x.get("channel") == "female")
        top = sorted(bs, key=lambda x: -x["read"])[:3]
        top_words = sorted(s["words"].items(), key=lambda kv: (-kv[1], -len(kv[0])))[:8]
        out.append({
            "key": key, "label": label, "desc": desc,
            "count": len(bs), "share": round(len(bs) / n * 100, 1) if n else 0,
            "readTotal": sum(reads),
            "avgRead": int(avg),
            "lift": round(avg / overall_avg, 2) if overall_avg else 0,
            "maleCount": male, "femaleCount": female,
            "topWords": [w for w, _ in top_words],
            "examples": [{"id": x["id"], "title": x["title"], "readCount": x["read"]} for x in top],
        })
    out.sort(key=lambda x: -x["count"])
    return out


def analyze_meme_categories(memes_all: list[dict], books_sub: list[dict], overall_avg: float):
    """把热梗按类别汇总：类别下命中作品数、在读表现、男女频、代表梗与代表作品。"""
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for m in memes_all:
        by_cat[m["cat"]].append(m)
    out = []
    for cat, items in by_cat.items():
        words = {m["w"] for m in items}
        bs = [b for b in books_sub if any(w in (b["title"] or "") or w in (b["abstract"] or "") for w in words)]
        reads = [b["read"] for b in bs]
        avg = sum(reads) / len(reads) if reads else 0
        male = sum(1 for b in bs if b.get("channel") == "male")
        female = sum(1 for b in bs if b.get("channel") == "female")
        top = sorted(bs, key=lambda b: -b["read"])[:3]
        out.append({
            "cat": cat,
            "memeCount": len(items),
            "count": len(bs),
            "share": round(len(bs) / len(books_sub) * 100, 1) if books_sub else 0,
            "avgRead": int(avg),
            "lift": round(avg / overall_avg, 2) if overall_avg else 0,
            "maleCount": male, "femaleCount": female,
            "topMemes": [m["w"] for m in items[:8]],
            "examples": [{"id": b["id"], "title": b["title"], "readCount": b["read"]} for b in top],
        })
    out.sort(key=lambda x: -x["count"])
    return out


def build_drill(books: list[dict], title_outs: dict, abstract_outs: dict, memes_outs: dict) -> dict:
    """构建倒排索引，供前端「点词/点结构/点套路 → 看具体作品并排序」按需加载。

    title_outs / abstract_outs / memes_outs 均为 {频道: 该频道的分析结果}（all / male / female）。
    这里把三个频道的词表合并后统一建索引：全频道和男频 / 女频榜单里出现的热词、热梗、前缀都能命中。
    （之前只传了 all 频道，导致切到男频 / 女频后有一批热词点进去是 0 本。）
    """
    drill: dict[str, dict[str, list[str]]] = {
        "styles": defaultdict(list),
        "memes": defaultdict(list),
        "memeCats": defaultdict(list),
        "titleWords": defaultdict(list),
        "abstractWords": defaultdict(list),
        "features": defaultdict(list),
        "prefix": defaultdict(list),
    }
    meme_words: dict[str, str] = {}
    for m_out in (memes_outs or {}).values():
        for m in (m_out or []):
            meme_words.setdefault(m["w"], m["cat"])
    title_words: set[str] = set()
    for t_out in (title_outs or {}).values():
        for x in (t_out or {}).get("hot", []):
            title_words.add(x["w"])
    abstract_words: set[str] = set()
    for a_out in (abstract_outs or {}).values():
        for x in (a_out or {}).get("hot", []):
            abstract_words.add(x["w"])
    for b in books:
        bid = b["id"]
        t = b["title"] or ""
        a = b["abstract"] or ""
        text = t + " " + a
        for key in book_style_hits(text):
            drill["styles"][key].append(bid)
        for w, cat in meme_words.items():
            if w in t or w in a:
                drill["memes"][w].append(bid)
                drill["memeCats"][cat].append(bid)
        for w in title_words:
            if w in t:
                drill["titleWords"][w].append(bid)
        for w in abstract_words:
            if w in a:
                drill["abstractWords"][w].append(bid)
        for f in title_features(t):
            drill["features"][f].append(bid)
        parts = COLON_RE.split(t, 1)
        if len(parts) == 2:
            pre = parts[0].strip()
            if 1 <= len(pre) <= 8:
                drill["prefix"][pre].append(bid)
    # 去重（同一本书可能多次命中同一倒排项）
    return {k: {w: list(dict.fromkeys(ids)) for w, ids in d.items()} for k, d in drill.items()}


# ---------------- 热词趋势（对比周期基准快照） ----------------
def build_gram_map(books_sub: list[dict], kind: str) -> dict[str, set]:
    m: dict[str, set] = {}
    for b in books_sub:
        text = b["title"] if kind == "title" else b["abstract"]
        s = set()
        for seg in SEP_RE.split(text or ""):
            seg = seg.strip()
            if len(seg) < 2:
                continue
            for g in ngrams(seg, 2, 4):
                if valid_gram(g):
                    s.add(g)
        m[b["id"]] = s
    return m


def agg_counts(ids, gram_map) -> Counter:
    c: Counter = Counter()
    for i in ids:
        s = gram_map.get(i)
        if s:
            c.update(s)
    return c


def word_stats(books_sub: list[dict], gram_map, kind: str):
    """返回 {word: [count, read_total]}，用于写入 word_daily。"""
    st: dict[str, list[int]] = {}
    for b in books_sub:
        s = gram_map.get(b["id"])
        if not s:
            continue
        rc = b["read"]
        for w in s:
            v = st.get(w)
            if v is None:
                st[w] = [1, rc]
            else:
                v[0] += 1
                v[1] += rc
    return st


def compare_counts(cur: Counter, base: Counter):
    cand = {w for w, c in cur.items() if c >= 8} | {w for w, c in base.items() if c >= 8}
    combined = {w: max(cur.get(w, 0), base.get(w, 0)) for w in cand}
    kept = maximal_filter(combined, ratio=0.85)
    rows = []
    for w in kept:
        c1 = cur.get(w, 0)
        c0 = base.get(w, 0)
        d = c1 - c0
        if abs(d) < 3:
            continue
        rows.append({"w": w, "cur": c1, "base": c0, "delta": d,
                     "pct": round(d / c0 * 100, 1) if c0 > 0 else None})
    rising = sorted([x for x in rows if x["delta"] > 0], key=lambda x: (-x["delta"], -x["cur"]))[:15]
    falling = sorted([x for x in rows if x["delta"] < 0], key=lambda x: (x["delta"], -x["cur"]))[:15]
    return {"rising": rising, "falling": falling}


def main():
    os.makedirs(WEB_DATA, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    latest = conn.execute("SELECT MAX(stat_date) FROM snapshots").fetchone()[0]
    rows = conn.execute(
        """
        SELECT b.book_id, b.title, b.author, b.abstract, s.read_count, b.channel, b.category_name, s.rank_type, b.creation_status
        FROM snapshots s JOIN books b ON b.book_id = s.book_id
        WHERE s.stat_date = ?
        """,
        (latest,),
    ).fetchall()

    # 周期基准（与 build.py 口径一致：7 / 30 天当天或之前最近一期）
    dates = [r[0] for r in conn.execute("SELECT DISTINCT stat_date FROM snapshots ORDER BY stat_date").fetchall()]

    def pick_base(days: int):
        if len(dates) < 2:
            return None, 0
        from datetime import date as _date
        latest_d = _date.fromisoformat(latest)
        target = latest_d - timedelta(days=days)
        best = None
        for d in dates:
            if d >= latest:
                continue
            dd = _date.fromisoformat(d)
            if dd <= target and (best is None or d > best):
                best = d
        if best is None:
            best = dates[0]
        span = (latest_d - _date.fromisoformat(best)).days
        return best, span

    periods = {}
    for key, days in (("week", 7), ("month", 30)):
        b, d = pick_base(days)
        periods[key] = {"base": b, "days": d}

    base_ids_by_date: dict[str, set] = {}
    for d in {p["base"] for p in periods.values() if p["base"]}:
        base_ids_by_date[d] = {r[0] for r in conn.execute("SELECT DISTINCT book_id FROM snapshots WHERE stat_date = ?", (d,)).fetchall()}

    books = [
        {"id": r[0], "title": r[1] or "", "author": r[2] or "", "abstract": r[3] or "", "read": int(r[4] or 0),
         "channel": r[5], "cat": r[6], "type": r[7], "status": r[8]}
        for r in rows
    ]
    total_books = len(books)
    # 趋势对比要用到基准日快照里、但已掉出最新榜单的书，所以词表/频道映射取 books 全表
    all_books = [
        {"id": r[0], "title": r[1] or "", "abstract": r[2] or "", "channel": r[3]}
        for r in conn.execute("SELECT book_id, title, abstract, channel FROM books").fetchall()
    ]
    channel_of = {b["id"]: b["channel"] for b in all_books}
    total_read = sum(b["read"] for b in books)
    overall_avg = total_read / total_books if total_books else 0
    print(f"[analyze] 统计日 {latest} | 作品 {total_books} | 平均在读 {overall_avg:.0f}")

    channel_books = {
        "all": books,
        "male": [b for b in books if b["channel"] == "male"],
        "female": [b for b in books if b["channel"] == "female"],
    }
    channels_meta = {}
    for ch, bs in channel_books.items():
        avg = (sum(b["read"] for b in bs) / len(bs)) if bs else 0
        channels_meta[ch] = {"totalBooks": len(bs), "overallAvgRead": int(avg)}

    title_out, abstract_out, memes_out, trends_out = {}, {}, {}, {}
    for ch, bs in channel_books.items():
        avg = (sum(b["read"] for b in bs) / len(bs)) if bs else 0
        title_out[ch] = analyze_title(bs, avg)
        abstract_out[ch] = analyze_abstract(bs, avg)
        memes_out[ch] = analyze_memes(bs, avg, with_channel_counts=(ch == "all"))
        print(f"[analyze] {ch}: 书名热词 {len(title_out[ch]['hot'])} | 简介热词 {len(abstract_out[ch]['hot'])} | 热梗 {len(memes_out[ch])} | 超15字 {title_out[ch]['lengthRule']['overCount']}")

    # 趋势：按频道 × 周期，对比基准日快照里的书单
    cur_ids_by_ch = {ch: {b["id"] for b in bs} for ch, bs in channel_books.items()}
    for kind in ("title", "abstract"):
        gram_map = build_gram_map(all_books, kind)
        for ch, bs in channel_books.items():
            if ch not in trends_out:
                trends_out[ch] = {}
            cur_ids = cur_ids_by_ch[ch]
            cur_counts = agg_counts(cur_ids, gram_map)
            for pkey, p in periods.items():
                if ch not in trends_out or pkey not in trends_out[ch]:
                    trends_out.setdefault(ch, {})
                base = p["base"]
                if not base:
                    trends_out[ch].setdefault(pkey, {})[kind] = {"available": False, "rising": [], "falling": [], "reason": "需要至少两期快照"}
                    continue
                base_ids = base_ids_by_date.get(base, set())
                if ch != "all":
                    base_ids = {i for i in base_ids if channel_of.get(i) == ch}
                base_counts = agg_counts(base_ids, gram_map)
                res = compare_counts(cur_counts, base_counts)
                res["available"] = True
                trends_out[ch].setdefault(pkey, {})[kind] = res
        # 写 word_daily（只存各频道 top 200，避免数据库膨胀）
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS word_daily(stat_date TEXT NOT NULL, kind TEXT NOT NULL, channel TEXT NOT NULL, word TEXT NOT NULL, count INTEGER, read_total INTEGER, PRIMARY KEY(stat_date, kind, channel, word))"
            )
            conn.execute("DELETE FROM word_daily WHERE stat_date = ? AND kind = ?", (latest, kind))
            for ch, bs in channel_books.items():
                st = word_stats(bs, gram_map, kind)
                top = sorted(st.items(), key=lambda kv: (-kv[1][0], -kv[1][1]))[:200]
                conn.executemany(
                    "INSERT OR REPLACE INTO word_daily(stat_date, kind, channel, word, count, read_total) VALUES (?,?,?,?,?,?)",
                    [(latest, kind, ch, w, v[0], v[1]) for w, v in top if v[0] >= 5],
                )
            conn.commit()
        except sqlite3.Error as e:
            print("[analyze] word_daily 写入失败：", e)
    conn.close()

    # 简介套路分类 + 热梗类别综合分析（分频道）
    styles_out = {}
    meme_cats_out = {}
    for ch, bs in channel_books.items():
        avg = (sum(b["read"] for b in bs) / len(bs)) if bs else 0
        styles_out[ch] = analyze_styles(bs, avg)
        meme_cats_out[ch] = analyze_meme_categories(memes_out[ch], bs, avg)
    # 下钻倒排索引（点任意词 / 结构 / 套路 → 看具体作品并排序）
    # 合并 all / male / female 三套词表，保证切到男频、女频后点热词也能命中作品
    drill = build_drill(books, title_out, abstract_out, memes_out)

    out = {
        "generatedAt": now_cn(),
        "statDate": latest,
        "totalBooks": total_books,
        "overallAvgRead": int(overall_avg),
        "periods": periods,
        "channels": channels_meta,
        "title": title_out,
        "abstract": abstract_out,
        "memes": memes_out,
        "memeDict": [{"cat": c, "words": ws} for c, ws in MEME_DICT],
        "memeCategories": meme_cats_out,
        "styles": styles_out,
        "styleMeta": [{"key": k, "label": l, "desc": d, "words": w} for k, l, d, w in ABSTRACT_STYLES],
        "trends": trends_out,
        "filters": {
            "titleHot": title_out["all"]["filters"]["titleHot"],
            "prefix": title_out["all"]["filters"]["prefix"],
            "catchy": title_out["all"]["filters"]["catchy"],
            "abstractHot": abstract_out["all"]["filters"]["abstractHot"],
            "titleLimit": TITLE_LIMIT,
        },
    }
    path = os.path.join(WEB_DATA, "words.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    drill_path = os.path.join(WEB_DATA, "drill.json")
    with open(drill_path, "w", encoding="utf-8") as f:
        json.dump(drill, f, ensure_ascii=False, separators=(",", ":"))
    print(f"[analyze] 书名热词 {len(title_out['all']['hot'])} | 前缀 {len(title_out['all']['prefix'])} | 网感榜 {len(title_out['all']['catchy'])} | 简介热词 {len(abstract_out['all']['hot'])} | 热梗 {len(memes_out['all'])} | 简介套路 {len(styles_out['all'])} | drill {len(drill['styles'])} 套路/{len(drill['memes'])} 梗 | 输出 {path}, {drill_path}")


if __name__ == "__main__":
    main()
