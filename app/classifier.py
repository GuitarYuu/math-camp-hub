"""相关性判断：这条通知是否与"研究生招生（夏令营/学术营/推免/直博/硕博招生）"有关。

规则打分（标题为主，正文为辅），灰色地带可选用大模型复核。
想调整判定标准，改下面的词表即可。
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

# (正则, 权重, 类别)。权重 3 = 强信号，2 = 招生类中频词，1 = 弱信号（只在正文里起作用）
POS = [
    (r"夏令营|学术营|冬令营|暑期学校|暑期课堂|交流营|研习营|体验营|研学营|暑期营|科学营|学科营|优秀大学生", 3, "camp"),
    (r"推免|推荐免试|免试攻读|保研", 3, "tuimian"),
    (r"直博", 3, "phd"),
    (r"博士(?:生)?(?:研究生)?[^，。；\s]{0,8}?(?:招生|录取|报名|入学考试)|招收博士|博士招生|博士生招生|申请[-—–]?考核制", 2, "phd"),
    (r"硕士(?:研究生)?(?:招生|报名|复试|调剂)|硕士招生|硕士研究生招生|考研|调剂|研究生复试|入学考试|考试大纲", 2, "kaoyan"),
    (r"研究生招生|研究生报名|招生简章|招生专业目录|招生宣传|招生咨询|招生考试|综合考核|录取办法|招生办法|"
     r"招生工作|研招|开放日|推免生|优秀营员|营员|招收研究生|接收研究生|交流论坛|大学生论坛|研招论坛|招生论坛", 2, "other"),
    (r"研究生|招生|博士|硕士|录取|报名|申请", 1, "other"),
]
NEG = [
    (r"招聘|诚聘|人才引进|博士后|讲座|学术报告|学术会议|答辩|学位评定|学位授予|选课|转专业|本科生招生|就业|招聘会", 3, ""),
    (r"研讨会|会议|论坛|竞赛|比赛|大赛|奖学金|评奖|评优|党委|党支部|党建|团委|学生会|工会|教职工|职称|岗位|晋升|"
     r"实习|培训|志愿者|社团|运动会|放假|安全|宿舍|图书馆|基金|项目申报|课题|论文|专利|学术交流|访问学者|"
     r"辅导员|期末|校历|体检|座谈|年会|表彰|换届|选举|巡视|巡察|教育|党课|实践|支教|慰问|捐赠|校友|文体|"
     r"课程", 1, ""),
]
# 标题结尾的词决定"这条通知是关于什么的"：结尾是招聘/分享会/讲座… 就不是招生通知，
# 前面即使有"夏令营"也一样（如"夏令营志愿者招募通知"）；"营员招募"不在此列，那是招生
TAIL_EVENT = re.compile(r"(招聘|分享会|讲座|报告|答辩|竞赛|比赛|大赛|就业|实习|培训|志愿者|工作人员|辅导员|交流会|座谈会|宣讲会|培养方案|培养计划)")
# 结尾是这些弱事件词、且整条标题没有强信号时，也不是招生通知（如"研究生招生工作会议"）
TAIL_WEAK_EVENT = re.compile(r"(会议|论坛|研讨会|工作坊|沙龙|课程|选课)")
STAGE_RESULT = re.compile(r"拟录取|公示|名单|优秀营员|结果|录取名单")
STAGE_ATTEND = re.compile(r"参营|营员须知|报到|入营|日程")

CATEGORY_LABEL = {"camp": "夏令营·学术营", "tuimian": "推免·预推免", "phd": "直博·博士招生",
                  "kaoyan": "考研·硕士招生", "other": "其他招生"}
CAT_PRIORITY = ["camp", "tuimian", "phd", "kaoyan", "other"]

_POS = [(re.compile(p), w, c) for p, w, c in POS]
_NEG = [(re.compile(p), w, c) for p, w, c in NEG]


@dataclass
class Verdict:
    relevant: bool
    category: str = "other"
    stage: str = "apply"
    score: float = 0.0
    reason: str = ""
    gray: bool = False          # 规则拿不准（调用方可抓正文或交给大模型复核）
    hits: list = field(default_factory=list)


def _hits(text: str, table, scale: float, cap: int = 3) -> tuple[float, list, bool]:
    """返回 (加权得分, 命中词, 是否含权重 3 的命中)。每个词最多计 cap 次。"""
    total, hits, strong = 0.0, [], False
    for rx, w, _ in table:
        found = rx.findall(text)
        if not found:
            continue
        n = min(len(found), cap)
        total += w * n * scale
        hits.extend(sorted(set(found))[:3])
        strong = strong or w == 3
    return total, hits, strong


def _category(title: str) -> str:
    cats = {c for rx, _, c in _POS if rx.search(title)}
    return next((c for c in CAT_PRIORITY if c in cats), "other")


def has_admission_keyword(title: str) -> bool:
    """标题里是否有招生类的强/中频词（不只是"研究生""博士"这种弱词）。"""
    t = title or ""
    return any(w >= 2 and rx.search(t) for rx, w, _ in _POS)


def rule_classify(title: str, body: str = "") -> Verdict:
    """返回判定。body 为空时可能返回 gray=True 表示需要正文才能定。"""
    t = re.sub(r"\s+", " ", title or "")
    tail = t[-10:]
    pos, pos_hits, strong_pos = _hits(t, _POS, 1.0)
    neg, neg_hits, strong_neg = _hits(t, _NEG, 1.0)
    stage = "result" if STAGE_RESULT.search(t) else ("attend" if STAGE_ATTEND.search(t) else "apply")
    cat = _category(t)

    def yes(reason):
        return Verdict(True, cat, stage, pos - neg, reason, hits=pos_hits)

    def no(reason):
        return Verdict(False, cat, stage, pos - neg, reason, hits=neg_hits or pos_hits)

    if TAIL_EVENT.search(tail):
        return no("标题结尾是招募/讲座/活动类词")
    if strong_neg and not strong_pos:
        return no("标题含招聘/讲座/答辩等强排除词")
    # "XX学科交流论坛报名通知" 这类招生宣传活动：结尾虽是论坛，但带报名且标题有招生词，留给正文判断
    calls_to_apply = any(w == 2 and rx.search(t) for rx, w, _ in _POS) and re.search(r"报名|申请", tail)
    if TAIL_WEAK_EVENT.search(tail) and not strong_pos and not calls_to_apply:
        return no("标题结尾是会议/论坛/课程类词")
    if strong_pos and neg == 0:
        return yes("标题命中：" + "、".join(pos_hits))
    if not strong_pos and neg == 0 and pos >= 4:
        return yes("标题命中：" + "、".join(pos_hits))
    if pos < 2 or pos <= neg:
        return no("标题无招生信号")

    # 灰色地带：需要正文
    if not body:
        return Verdict(False, cat, stage, pos - neg, "需正文判断", gray=True)
    bpos, bhits, _ = _hits(body, _POS, 0.5, cap=4)
    bneg, bnhits, _ = _hits(body, _NEG, 0.5, cap=4)
    # 正文抓不到或几乎没有内容（只有页脚、"详见附件"）：只看标题。命中过招生类词的倾向收录，宁可多收不可漏掉；
    # 只有"研究生/博士"这类弱词的不收（"博士研究生中期考核…"）
    if len(body) < 150 and pos - neg >= 2 and has_admission_keyword(t):
        return Verdict(True, cat, stage, pos - neg, "标题倾向招生（正文不可用）", hits=pos_hits)
    total = pos + bpos - neg - bneg
    return Verdict(total >= 4, cat, stage, total, "标题+正文综合判定", hits=pos_hits + bhits + bnhits)


# ---------- 可选：大模型复核（OpenAI 兼容接口；默认智谱 GLM） ----------

LLM_SYSTEM = ("你是高校数学学院通知的分类助手。判断给定通知是否与研究生招生有关，包括：优秀大学生夏令营、"
              "学术营/冬令营/暑期学校、推免(推荐免试/保研)、直博、硕博研究生招生报名/简章等。"
              "学术讲座、招聘、竞赛、奖学金、课程安排、会议论坛等不算。"
              '只输出 JSON：{"relevant": true/false, "category": "camp|tuimian|phd|kaoyan|other", "reason": "简短理由"}')


def llm_enabled() -> bool:
    return bool(os.environ.get("MATHHUB_LLM_API_KEY"))


def llm_classify(title: str, body: str = "") -> Verdict | None:
    """大模型复核；未配置或调用失败返回 None（调用方回退到规则结果）。"""
    key = os.environ.get("MATHHUB_LLM_API_KEY")
    if not key:
        return None
    try:
        import requests
        r = requests.post(
            os.environ.get("MATHHUB_LLM_BASE_URL", "https://open.bigmodel.cn/api/paas/v4").rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": os.environ.get("MATHHUB_LLM_MODEL", "glm-4-flash"),
                  "messages": [{"role": "system", "content": LLM_SYSTEM},
                               {"role": "user", "content": f"标题：{title}\n正文：{body[:1500]}"}],
                  "temperature": 0, "thinking": {"type": "disabled"}},
            timeout=30)
        content = r.json()["choices"][0]["message"]["content"]
        m = re.search(r"\{.*\}", content, re.S)
        data = json.loads(m.group(0) if m else "{}")
        cat = data.get("category") if data.get("category") in CATEGORY_LABEL else "other"
        return Verdict(bool(data.get("relevant")), cat, "apply", 0, f"大模型：{data.get('reason', '')}")
    except Exception as e:  # 网络/解析/额度问题都不该中断抓取
        return None


def resolve_gray(v: Verdict, title: str, body: str) -> Verdict:
    """规则拿不准(v.gray)时，结合正文再判一次；仍有关注价值的话可让大模型把关。"""
    if not v.gray:
        return v
    v = rule_classify(title, body)
    if llm_enabled():
        lv = llm_classify(title, body)
        if lv:
            return lv
    return v
