# 用途：M3-1 題庫（2026-12-01）。PRD F-TST-1：題目由變量（行業、用途、尺寸、平台、風格、限制）組合生成，
#       DeepSeek 按模板出題，管理員審核後入庫。本模塊含：首批模板種子、變量組合、出題提示詞、按題型校驗、
#       生成入庫（pending）、審核（approve／reject／retire）、編輯、統計、後台操作日誌。
#       需題圖或鏡頭的題型（find_errors）此處只生成「出題方案」（每張圖的生成提示詞＋埋錯清單），媒體在 M3-2 製作，
#       media_status=pending 的題目審核通過後也不會下發，直到媒體就緒。
from __future__ import annotations

import hashlib
import json
import os
import random
import re
from collections.abc import Callable
from datetime import datetime, timezone
from itertools import product

from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from .models import AdminAuditLog, Question, QuestionTemplate

MAX_GEN_PER_CALL = 10  # 一次最多生成幾題（控費用）
STATUSES = ("pending", "approved", "rejected", "retired")
# 審核狀態轉換：pending 可通過或拒絕；approved 可下架；rejected／retired 為終態
TRANSITIONS = {("pending", "approve"): "approved", ("pending", "reject"): "rejected",
               ("approved", "retire"): "retired"}

# 找錯題的失真類別（A1-3 圖片；B1-4 鏡頭），與技能種子 learn_topics 一致
IMG_ERR = ("手指", "文字亂碼", "產品變形", "材質", "光影", "透視")
SHOT_ERR = ("畫面閃爍", "角色不一致", "肢體異常", "物體穿模", "運動不連貫", "背景變形")
# M11-6（f）原理圖找錯（題目 content.cat_set="sch"，或路線 C 技能代碼以 H 開頭）；與 hwcheck.schematic.CATEGORIES 一致
SCH_ERR = ("極性接反", "缺限流電阻", "短路", "缺上下拉電阻", "參數不當", "漏接或錯接")

# M15-3（2026-12-12 用戶定）停用「找錯題＋人工標註」：這兩個模板不再出題、不再下發（數據保留）；
#       答案由程序生成的原理圖找錯（sch_findfault）不受影響
RETIRED_TEMPLATES = ("A1-3-find-img-errors-v1", "B1-4-find-shot-errors-v1")

LLM = Callable[[str, str], tuple[dict, int, str]]  # (system, user) → (JSON 結果, tokens, 模型名)
# M13-2（c，2026-12-11）選擇題（qtype=choice）只作練習題：入庫即 practice_only＝True，不進正式抽題；
#       線上暫無練習模式，留給 M14-3 本地練習模式使用（是否在線上開練習入口待用戶確認）
PRACTICE_QTYPES = ("choice",)
CHOICE_TYPES = ("single", "multi", "tf")  # 單選、多選、判斷
CITED_ONLY_TEMPLATES = ("A1-3-choice-v1", "A1-2-choice-v1", "B1-4-choice-v1",
                        "C0-1-choice-v1", "C0-2-choice-v1", "C0-3-choice-v1", "C0-5-choice-v1", "C1-3-choice-v1", "C1-4-choice-v1")  # M13-2g（b／c）只供引用導入、不用模型生成的模板

# M13-2e（2026-12-11）前期免審：用戶 12-11「前期暫不審核，先把基礎題庫發佈上去」。DeepSeek 生成、引用導入（及 M13-3 自出題）
#       通過校驗與許可白名單的題目入庫即 approved；環境變量 QBANK_AUTO_APPROVE=0 關閉即恢復 pending＋人工審核。
#       後台仍可下架（approved→retired）；需媒體的題 media_status 未就緒照舊不下發。
AUTO_REVIEWER = "auto-prelaunch"
AUTO_NOTE = "前期免審（QBANK_AUTO_APPROVE=1，用戶 2026-12-11 決定；後台可下架）"


def auto_approve_on() -> bool:
    """前期免審開關（默認開；0／false／off／no 為關）。"""
    return os.environ.get("QBANK_AUTO_APPROVE", "1").strip().lower() not in ("0", "false", "off", "no", "")


def initial_review() -> dict:
    """新入庫題目的審核欄位：免審開時直接 approved 並記免審人與說明，否則 pending。"""
    if auto_approve_on():
        return {"status": "approved", "reviewed_by": AUTO_REVIEWER, "review_note": AUTO_NOTE,
                "reviewed_at": datetime.now(timezone.utc)}
    return {"status": "pending"}

# ---------------- 首批模板（只覆蓋純文字可出題或可先出方案的技能；其他技能在 M3-2／M4 補） ----------------

TEMPLATES: list[dict] = [
    {
        "code": "B1-1-fix-script-v1", "skill_code": "B1-1", "kind": "micro", "qtype": "fix_script",
        "title": "修改一段 AI 寫的短視頻腳本", "time_limit_sec": 480, "needs_media": False,
        "variables": {
            "行業": ["餐飲", "美妝", "教育培訓", "本地旅遊", "家居", "數碼 3C", "健身", "寵物用品"],
            "平台": ["抖音", "小紅書", "視頻號", "快手"],  # M3-1b（2026-12-01）本期只服務中國用戶，去掉境外平台
            "時長": ["15 秒", "30 秒", "45 秒"],
            "用途": ["新品種草", "門店引流", "活動促銷", "品牌故事"],
        },
        "gen_instructions": (
            "寫一段由 AI 生成、但有明顯問題的短視頻分鏡腳本，讓考生在 8 分鐘內找出並改正。"
            "腳本 5–8 個鏡頭；埋入 4–6 個問題，類別從：開頭 3 秒無鉤子、時長超出平台、賣點不清、"
            "鏡頭無法拍攝或成本過高、台詞與畫面不符、缺少行動號召、違反廣告法用語、事實錯誤 中選。"
            "每個問題要寫清在哪個鏡頭、屬哪類、為什麼是問題、怎樣改。"
            # M3-1b：#40 的「時長超出」實際未超出，補一條確實成立的要求
            "每個埋入的問題必須確實成立、可從腳本本身看出（例如選「時長超出平台」時，各鏡頭秒數合計必須明顯超出目標時長）；"
            "平台規則、廣告法按中國內地口徑。"),
    },
    {
        "code": "A1-1-prompt-brief-v1", "skill_code": "A1-1", "kind": "micro", "qtype": "prompt_gen",
        "title": "按簡報寫提示詞並在題內生成", "time_limit_sec": 600, "needs_media": False,
        "variables": {
            "行業": ["茶飲", "護膚品", "運動鞋", "親子教育", "咖啡館", "智能家居", "文旅景區"],
            "用途": ["電商主圖背景", "社交媒體封面", "活動 Banner", "插畫配圖"],
            "尺寸": ["1:1（800×800）", "3:4（1080×1440）", "16:9（1920×1080）"],
            "風格": ["清新扁平", "寫實攝影感", "國潮", "極簡留白", "3D 卡通"],
            "限制": ["主體居中並留出上方 1/3 放文字", "不出現任何文字", "畫面不超過 3 種主色", "不出現人物"],
        },
        "gen_instructions": (
            "寫一份設計簡報，讓考生在 10 分鐘內寫提示詞、在題內生成最多 4 張圖並選出 1 張交卷。"
            "簡報要具體（品牌調性、目標人群、畫面必須有和不能有的元素）；"
            "再列出 4–6 條（最多 6 條）評分檢查點（可從圖片上客觀判斷，例如尺寸比例、留白位置、主色數量、禁用元素是否出現）。"),
    },
    {
        "code": "A1-3-find-img-errors-v1", "skill_code": "A1-3", "kind": "micro", "qtype": "find_errors",
        "title": "識別 AI 圖失真（10 張，5 分鐘）", "time_limit_sec": 300, "needs_media": True,
        "variables": {
            "行業": ["電商產品", "餐飲美食", "人像廣告", "家居室內", "汽車", "珠寶首飾"],
            "用途": ["電商主圖", "海報", "社交媒體配圖"],
            "風格": ["寫實攝影", "商業棚拍", "生活方式場景"],
        },
        "gen_instructions": (
            "設計一套找錯題：10 張待生成的 AI 圖。每張寫一條給出圖模型的中文提示詞（主體＋場景＋風格＋構圖），"
            "並列出這張圖要埋入的失真（0–2 個），類別只能從：" + "、".join(IMG_ERR) + " 中選；"
            "每個失真寫明在畫面哪個位置、看起來是什麼樣。10 張中 2–4 張不埋錯（乾淨圖），其餘每張 1–2 個。"),
    },
    {
        "code": "B1-4-find-shot-errors-v1", "skill_code": "B1-4", "kind": "micro", "qtype": "find_errors",
        "title": "檢查鏡頭可用性（10 個鏡頭，5 分鐘）", "time_limit_sec": 300, "needs_media": True,
        "variables": {
            "行業": ["美食探店", "旅遊風光", "產品展示", "人物口播", "運動健身"],
            "鏡頭運動": ["固定機位", "緩慢推進", "環繞", "跟拍"],
            "風格": ["寫實", "電影感", "明亮商業"],
        },
        "gen_instructions": (
            "設計一套找錯題：10 個待生成的 5 秒 AI 視頻鏡頭。每個寫一條給視頻模型的中文提示詞（主體＋動作＋場景＋鏡頭運動），"
            "並列出要埋入的問題（0–2 個），類別只能從：" + "、".join(SHOT_ERR) + " 中選；"
            "每個問題寫明出現在第幾秒附近、畫面哪裡。10 個中 2–4 個不埋錯（可用鏡頭），其餘每個 1–2 個。"),
    },
    # ---- M4-3（2026-12-01）作品驗證：48 小時窗口，交成品＋過程證據；評分表用技能種子的公開 rubric ----
    {
        "code": "A1-1-work-brief-v1", "skill_code": "A1-1", "kind": "work", "qtype": "work_brief",
        "title": "按簡報做一組 AI 設計素材（48 小時）", "time_limit_sec": 48 * 3600, "needs_media": False,
        "variables": {
            "行業": ["茶飲", "護膚品", "運動鞋", "親子教育", "咖啡館", "智能家居", "文旅景區", "寵物用品"],
            "用途": ["電商詳情頁配圖", "社交媒體系列封面", "活動主視覺延展", "品牌插畫"],
            "平台": ["小紅書", "淘寶／天貓", "微信公眾號", "抖音"],  # M3-1b 去掉境外平台
            "風格": ["清新扁平", "寫實攝影感", "國潮", "極簡留白", "3D 卡通"],
        },
        "gen_instructions": (
            "寫一份真實的設計簡報，讓考生在 48 小時內用 AI 工具（可用題內生成，也可用自己的即夢、可靈等帳號）"
            "做一組 4 張風格統一的素材並交成品。簡報要具體（品牌調性、目標人群、目標、畫面必須有和不能有的元素）；"
            "deliverables 列 4 張圖，每張寫清用途和尺寸；process_required 列要交的過程證據"
            "（如：每張圖的最終提示詞和參數、挑選和迭代記錄截圖、一段說明為什麼這樣改）。"),
    },
    {
        "code": "B1-3-work-shots-v1", "skill_code": "B1-3", "kind": "work", "qtype": "work_brief",
        "title": "按分鏡生成 3 個 AI 視頻鏡頭（48 小時）", "time_limit_sec": 48 * 3600, "needs_media": False,
        "variables": {
            "行業": ["美食探店", "旅遊風光", "產品展示", "運動健身", "家居生活"],
            "平台": ["抖音", "小紅書", "視頻號"],
            "鏡頭運動": ["緩慢推進", "環繞", "跟拍", "固定機位加主體運動"],
            "風格": ["寫實", "電影感", "明亮商業"],
        },
        "gen_instructions": (
            "寫一份 3 個鏡頭的分鏡簡報，讓考生在 48 小時內用 AI 視頻工具（可用題內生成，也可用自己的即夢、可靈等帳號）"
            "生成 3 個 5 秒鏡頭，同一角色或主體在 3 個鏡頭中保持一致。簡報寫清品牌調性、目標人群、目標、必須有和不能有的元素；"
            "deliverables 列 3 個鏡頭，每個寫清畫面內容、鏡頭運動和時長；process_required 列要交的過程證據"
            "（如：每個鏡頭的提示詞和首幀圖、生成記錄截圖、廢棄鏡頭及原因）。"),
    },
    # ---- M13-2（c，2026-12-11）基本功選擇題（練習題，practice_only）：主要由 cited.py 導入改編引用題 ----
    {
        "code": "B0-4-choice-v1", "skill_code": "B0-4", "kind": "micro", "qtype": "choice",
        "title": "拍攝與燈光基礎（選擇題，練習）", "time_limit_sec": 300, "needs_media": False,
        "variables": {"主題": ["燈光", "相機設置", "拍攝流程"]},
        "gen_instructions": (
            "出 4–6 道拍攝與燈光基礎選擇題（單選、多選或判斷），場景用短視頻和產品拍攝的真實工作；"
            "每題給選項、正確答案序號（從 0 開始）和一句解析。答案必須唯一確定，不考冷門術語。"),
    },
    # M13-2g（2026-12-11）A0-4 色彩與構圖基礎選擇題（練習題）：首批改編自 Wikiversity（CC BY-SA）
    {
        "code": "A0-4-choice-v1", "skill_code": "A0-4", "kind": "micro", "qtype": "choice",
        "title": "色彩與構圖基礎（選擇題，練習）", "time_limit_sec": 300, "needs_media": False,
        "variables": {"主題": ["色彩基礎", "配色應用", "構圖"]},
        "gen_instructions": (
            "出 4–6 道色彩與構圖基礎選擇題（單選、多選或判斷），場景用海報、電商圖、社交媒體封面等真實設計工作；"
            "不依賴圖片，顏色用文字描述；每題給選項、正確答案序號（從 0 開始）和一句解析。答案必須唯一確定。"),
    },
    # M13-2g（b，2026-12-11）帶題內圖片的對比選擇題（練習題）：只由 cited.py 導入 GenAI-Bench 等開源評測集
    #       （人工投票作參考答案；圖片只取開源模型生成條目，存 app/media/cited/）；不用模型生成（見 CITED_ONLY_TEMPLATES）
    {
        "code": "A1-3-choice-v1", "skill_code": "A1-3", "kind": "micro", "qtype": "choice",
        "title": "AI 图对比：哪张可交付（选择题，练习）", "time_limit_sec": 300, "needs_media": False,
        "variables": {"主題": ["對比挑選"]},
        "gen_instructions": "只用於引用題導入：每小題兩張 AI 生成圖＋原提示詞，判斷哪張符合要求、可交付，或兩張都不可交付。",
    },
    {
        "code": "A1-2-choice-v1", "skill_code": "A1-2", "kind": "micro", "qtype": "choice",
        "title": "AI 初稿挑选：哪张值得精修（选择题，练习）", "time_limit_sec": 300, "needs_media": False,
        "variables": {"主題": ["初稿挑選"]},
        "gen_instructions": "只用於引用題導入：每小題兩張 AI 初稿＋需求，判斷哪張更接近要求、人工修改量更少，或兩張都應重新生成。",
    },
    # M13-2g（c，2026-12-11）B1-4 鏡頭判讀選擇題（練習題）：只由 cited.py 導入 VideoFeedback（Apache-2.0）人工 5 維評分，
    #       每小題給同一段 AI 鏡頭均勻抽取的 4 幀＋原提示詞，判斷主要問題；視頻只取開源許可模型生成條目
    {
        "code": "B1-4-choice-v1", "skill_code": "B1-4", "kind": "micro", "qtype": "choice",
        "title": "AI 镜头判读：主要问题在哪（选择题，练习）", "time_limit_sec": 300, "needs_media": False,
        "variables": {"主題": ["鏡頭判讀"]},
        "gen_instructions": "只用於引用題導入：每小題給一段 AI 鏡頭的 4 幀＋原提示詞，判斷可用或主要問題（畫質、前後一致、動態、切題、常識）。",
    },
    {
        "code": "B0-5-choice-v1", "skill_code": "B0-5", "kind": "micro", "qtype": "choice",
        "title": "數據復盤基礎（選擇題，練習）", "time_limit_sec": 300, "needs_media": False,
        "variables": {"主題": ["抽樣與偏差", "均值與中位數", "比例與結論"]},
        "gen_instructions": (
            "出 4–6 道短視頻數據復盤選擇題（單選、多選或判斷）：給一小段數據或結論，判斷結論是否成立、該用哪個指標；"
            "每題給選項、正確答案序號（從 0 開始）和一句解析。數字要自洽，答案必須唯一確定。"),
    },
    # M15-4（2026-12-12）路線 C 練習選擇題：只由 cited.py 導入 Socratic Electronics（CC BY，題目附作者答案）改編題
    *({
        "code": f"{sk}-choice-v1", "skill_code": sk, "kind": "micro", "qtype": "choice",
        "title": title, "time_limit_sec": 300, "needs_media": False, "variables": {"主題": topics},
        "gen_instructions": "只用於引用題導入：開放許可的電子／電機教學題改寫為選擇題，答案依原作者公佈的答案。",
    } for sk, title, topics in (
        ("C0-1", "電路讀圖與計算（選擇題，練習）", ["分壓電路", "MOSFET 與故障判讀"]),
        ("C0-2", "PCB 製造術語（選擇題，練習）", ["PCB 製造術語"]),
        ("C0-3", "單片機程序基礎（選擇題，練習）", ["程序流程與故障判讀", "邏輯判斷與端口輸出"]),
        ("C0-5", "儀表使用與焊接（選擇題，練習）", ["儀表使用", "焊接"]),
        ("C1-3", "傳感器與模數轉換（選擇題，練習）", ["模數轉換", "電位器與讀數判讀"]),
        ("C1-4", "直流電機原理與控制（選擇題，練習）", ["直流電機原理", "電機控制與制動"]))),
]


def seed_templates(conn: Connection) -> int:
    """冪等寫入首批模板（按 code upsert；M9-6：後台改過的模板只補缺不覆蓋）；返回條數。"""
    from .catalog_admin import edited_codes

    keep = edited_codes(conn, "template")
    st = pg_insert(QuestionTemplate).values(TEMPLATES)
    cols = [c for c in TEMPLATES[0] if c != "code"]
    conn.execute(st.on_conflict_do_update(index_elements=["code"], set_={c: st.excluded[c] for c in cols},
                                          where=QuestionTemplate.code.notin_(keep) if keep else None))
    conn.execute(update(QuestionTemplate).where(QuestionTemplate.code.in_(RETIRED_TEMPLATES)).values(active=False))
    return len(TEMPLATES)


# ---------------- 變量組合 ----------------

def combo_key(variables: dict) -> str:
    """變量組合的穩定哈希（鍵排序後 sha1）。"""
    return hashlib.sha1(json.dumps(variables, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def all_combos(variables: dict) -> list[dict]:
    """全部變量組合（笛卡爾積，鍵按原順序）。"""
    keys = list(variables)
    return [dict(zip(keys, vals)) for vals in product(*(variables[k] for k in keys))]


def pick_combos(variables: dict, n: int, used: set[str], rng: random.Random | None = None) -> list[dict]:
    """隨機挑 n 個未用過的組合（不足則全部返回）。"""
    rng = rng or random.Random()
    free = [c for c in all_combos(variables) if combo_key(c) not in used]
    rng.shuffle(free)
    return free[:n]


# ---------------- 出題提示詞 ----------------

SCHEMAS = {
    "fix_script": ('{"stem":"給考生的題目說明","script":[{"shot_no":1,"visual":"畫面","voiceover":"台詞或字幕",'
                   '"duration_sec":3}],"planted_issues":[{"shot_no":1,"category":"類別","why":"為什麼是問題","fix":"怎樣改"}]}'),
    "prompt_gen": ('{"stem":"給考生的題目說明","brief":{"brand":"品牌與調性","audience":"目標人群",'
                   '"must_have":["必須有"],"must_not":["不能有"]},"checklist":["評分檢查點"]}'),
    "find_errors": ('{"stem":"給考生的題目說明","items":[{"no":1,"gen_prompt":"給生成模型的提示詞",'
                    '"planted_errors":[{"category":"類別","where":"位置或時間點","looks_like":"看起來是什麼樣"}]}]}'),
    "work_brief": ('{"stem":"給考生的題目說明","brief":{"brand":"品牌與調性","audience":"目標人群","goal":"這組作品要達成什麼",'
                   '"must_have":["必須有"],"must_not":["不能有"]},"deliverables":[{"name":"成品名稱","media":"image 或 video",'
                   '"spec":"尺寸或時長、用途"}],"process_required":["要交的過程證據"]}'),
    "choice": ('{"stem":"給考生的題目說明","items":[{"q":"題目","type":"single 或 multi 或 tf",'
               '"options":["選項"],"answer":[0],"explain":"一句解析"}]}'),
}

SYSTEM = ("你是 Transkill 技能測試的出題員，為中國內地和香港的設計、視頻、AI 硬件崗位求職者出題（默認 AI 工具一律用中國大模型和國產工具）。"
          "題目要貼近真實工作，不出現真實品牌名和真人姓名，不涉及政治、醫療功效和違法內容。"
          "全部文字用繁體中文。只輸出一個 JSON 對象，不要任何其他文字。")


def build_prompt(tpl: dict, skill_name: str, variables: dict) -> tuple[str, str]:
    """組裝給 DeepSeek 的 (system, user) 提示詞。"""
    var_txt = "；".join(f"{k}：{v}" for k, v in variables.items())
    limit = ("48 小時內完成，可分多次提交" if tpl.get("kind") == "work"
             else f"限時 {tpl['time_limit_sec'] // 60} 分鐘，手機作答")
    user = (f"技能：{tpl['skill_code']} {skill_name}\n題目類型：{tpl['title']}（{limit}）\n"
            f"本題變量：{var_txt}\n要求：{tpl['gen_instructions']}\n"
            f"輸出 JSON 結構：{SCHEMAS[tpl['qtype']]}")
    return SYSTEM, user


# ---------------- 按題型校驗 ----------------

def _s(v, maxlen: int = 600) -> bool:
    return isinstance(v, str) and 0 < len(v.strip()) <= maxlen


def _target_sec(variables: dict | None) -> int | None:
    """從模板變量「時長」（如「30 秒」）取目標秒數；沒有則 None。"""
    m = re.match(r"\s*(\d+)", str((variables or {}).get("時長", "")))
    return int(m.group(1)) if m else None


def _duration_errs(shots: list, iss: list, target: int) -> list[str]:
    """M3-1b：改腳本題時長一致性——埋了「時長」類問題則合計須超出目標；沒埋則合計不得超出（否則是未列出的錯）。"""
    durs = [s.get("duration_sec") for s in shots]
    if not all(isinstance(d, (int, float)) and d > 0 for d in durs):
        return ["鏡頭 duration_sec 缺失"]
    total = sum(durs)
    planted = any("時長" in str(i.get("category", "")) or "时长" in str(i.get("category", "")) for i in iss)
    if planted and total <= target:
        return [f"埋了時長問題但合計 {total:g} 秒未超出目標 {target} 秒"]
    if not planted and total > target:
        return [f"合計 {total:g} 秒超出目標 {target} 秒，卻沒有列為埋入問題"]
    return []


def _choice_errs(items) -> list[str]:
    """M13-2（c）選擇題校驗：3–10 小題；選項 2–6 個且不重複；答案為合法序號——單選／判斷恰 1 個，判斷題 2 個選項，多選 ≥1 個。"""
    if not isinstance(items, list) or not 3 <= len(items) <= 10:
        return ["items 需 3–10 小題"]
    errs: list[str] = []
    for n, it in enumerate(items, 1):
        if not (isinstance(it, dict) and _s(it.get("q"), 300) and it.get("type") in CHOICE_TYPES):
            errs.append(f"第 {n} 小題缺題目或題型不在 {'／'.join(CHOICE_TYPES)}")
            continue
        opts, ans = it.get("options"), it.get("answer")
        if not (isinstance(opts, list) and 2 <= len(opts) <= 6 and all(_s(o, 150) for o in opts)
                and len({o.strip() for o in opts}) == len(opts)):
            errs.append(f"第 {n} 小題選項需 2–6 個、不重複")
            continue
        if it["type"] == "tf" and len(opts) != 2:
            errs.append(f"第 {n} 小題判斷題需正好 2 個選項")
        if not (isinstance(ans, list) and ans and all(isinstance(a, int) and not isinstance(a, bool)
                                                       and 0 <= a < len(opts) for a in ans) and len(set(ans)) == len(ans)):
            errs.append(f"第 {n} 小題答案序號不合法")
        elif it["type"] in ("single", "tf") and len(ans) != 1:
            errs.append(f"第 {n} 小題單選／判斷只能有 1 個答案")
        if "explain" in it and not _s(it["explain"], 300):
            errs.append(f"第 {n} 小題解析過長或為空")
        if "images" in it:
            errs += [f"第 {n} 小題{e}" for e in _choice_image_errs(it["images"])]
    return errs


# M13-2g（b，2026-12-11）選擇題小題可帶 1–4 張題內圖片（如兩張 AI 圖對比挑選）：只允許 app/media/cited/ 下的本地文件，
#       相對路徑白名單字符、不得含 ..；文件是否存在由導入方（cited.py）核對。
CHOICE_IMG_RE = re.compile(r"^cited/[a-z0-9][a-z0-9_\-]*(/[a-z0-9][a-z0-9_\-]*)*\.(jpg|jpeg|png|webp)$")


def _choice_image_errs(imgs) -> list[str]:
    """校驗選擇題小題的題內圖片列表：1–4 張，每張 {label: 1–4 字, file: cited/ 下相對路徑}，標籤不重複。"""
    if not (isinstance(imgs, list) and 1 <= len(imgs) <= 4):
        return ["圖片需 1–4 張"]
    if not all(isinstance(m, dict) and _s(m.get("label"), 4) and isinstance(m.get("file"), str)
               and CHOICE_IMG_RE.match(m["file"]) for m in imgs):
        return ["圖片需有標籤（≤4 字）和 cited/ 下的本地文件路徑"]
    if len({m["label"].strip() for m in imgs}) != len(imgs):
        return ["圖片標籤重複"]
    return []


def validate(qtype: str, c: dict, route: str = "A", variables: dict | None = None) -> list[str]:
    """校驗生成內容（route 決定找錯題的類別：A 圖片、B 鏡頭；variables 用於改腳本題時長核對）；返回問題列表（空＝通過）。"""
    errs: list[str] = []
    if not isinstance(c, dict):
        return ["不是 JSON 對象"]
    if not _s(c.get("stem")):
        errs.append("stem 缺失或過長")
    if qtype == "fix_script":
        shots = c.get("script")
        if not isinstance(shots, list) or not 5 <= len(shots) <= 8:
            return errs + ["script 需 5–8 個鏡頭"]
        nos = set()
        for s in shots:
            if not (isinstance(s, dict) and isinstance(s.get("shot_no"), int) and _s(s.get("visual"), 300)
                    and isinstance(s.get("voiceover", ""), str)):
                errs.append("鏡頭格式錯誤")
                break
            nos.add(s["shot_no"])
        iss = c.get("planted_issues")
        if not isinstance(iss, list) or not 4 <= len(iss) <= 6:
            errs.append("planted_issues 需 4–6 個")
        else:
            for i in iss:
                if not (isinstance(i, dict) and i.get("shot_no") in nos and _s(i.get("category"), 40)
                        and _s(i.get("why"), 300) and _s(i.get("fix"), 300)):
                    errs.append("埋錯項格式錯誤或鏡頭號不存在")
                    break
            target = _target_sec(variables)
            if not errs and target:
                errs += _duration_errs(shots, iss, target)
    elif qtype == "prompt_gen":
        b = c.get("brief")
        if not (isinstance(b, dict) and _s(b.get("brand"), 300) and _s(b.get("audience"), 200)
                and isinstance(b.get("must_have"), list) and b["must_have"] and isinstance(b.get("must_not"), list)):
            errs.append("brief 格式錯誤")
        ck = c.get("checklist")
        if not (isinstance(ck, list) and 3 <= len(ck) <= 8 and all(_s(x, 200) for x in ck)):
            errs.append("checklist 需 3–8 條")
    elif qtype == "find_errors":
        cats = SCH_ERR if (c.get("cat_set") == "sch" or route == "H") else (SHOT_ERR if route == "B" else IMG_ERR)
        items = c.get("items")
        if not isinstance(items, list) or len(items) != 10:
            return errs + ["items 需正好 10 個"]
        clean = 0
        for it in items:
            pe = it.get("planted_errors") if isinstance(it, dict) else None
            if not (isinstance(it, dict) and _s(it.get("gen_prompt"), 400) and isinstance(pe, list) and len(pe) <= 2):
                errs.append("item 格式錯誤")
                break
            if not pe:
                clean += 1
            for e in pe:
                if not (isinstance(e, dict) and e.get("category") in cats and _s(e.get("where"), 100)
                        and _s(e.get("looks_like"), 200)):
                    errs.append("埋錯類別不在允許範圍或缺說明")
                    break
        if not errs and not 2 <= clean <= 4:
            errs.append(f"乾淨項需 2–4 個，實際 {clean}")
    elif qtype == "work_brief":
        b = c.get("brief")
        if not (isinstance(b, dict) and _s(b.get("brand"), 300) and _s(b.get("audience"), 200) and _s(b.get("goal"), 300)
                and isinstance(b.get("must_have"), list) and b["must_have"] and isinstance(b.get("must_not"), list)):
            errs.append("brief 格式錯誤")
        dl = c.get("deliverables")
        if not (isinstance(dl, list) and 1 <= len(dl) <= 6 and all(
                isinstance(d, dict) and _s(d.get("name"), 80) and d.get("media") in ("image", "video")
                and _s(d.get("spec"), 200) for d in dl)):
            errs.append("deliverables 需 1–6 項，media 為 image／video")
        pr = c.get("process_required")
        if not (isinstance(pr, list) and 1 <= len(pr) <= 6 and all(_s(x, 200) for x in pr)):
            errs.append("process_required 需 1–6 條")
    elif qtype == "choice":
        errs += _choice_errs(c.get("items"))
    else:
        errs.append(f"未知題型：{qtype}")
    return errs


# ---------------- DeepSeek 調用 ----------------

def deepseek_llm(system: str, user: str, temperature: float = 1.0) -> tuple[dict, int, str]:
    """調用 DeepSeek（JSON 輸出）；返回 (結果, 總 tokens, 模型名)。密鑰從配置讀取，不打印。"""
    import httpx

    from . import budget
    from .config import get_settings

    s = get_settings()
    if not s.DEEPSEEK_API_KEY:
        raise RuntimeError("未配置 DEEPSEEK_API_KEY")
    r = httpx.post(f"{s.DEEPSEEK_BASE_URL.rstrip('/')}/chat/completions", timeout=180,
                   headers={"Authorization": f"Bearer {s.DEEPSEEK_API_KEY.get_secret_value()}"},
                   json={"model": s.DEEPSEEK_MODEL, "temperature": temperature, "response_format": {"type": "json_object"},
                         "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
    r.raise_for_status()
    budget.note_ok(s.DEEPSEEK_BASE_URL)
    d = r.json()
    return json.loads(d["choices"][0]["message"]["content"]), int(d.get("usage", {}).get("total_tokens", 0)), d.get("model", s.DEEPSEEK_MODEL)


# ---------------- 生成、審核、編輯、統計 ----------------

def audit(conn: Connection, actor: str, action: str, target: str = "", detail: dict | None = None, ip: str = "") -> None:
    """寫一條後台操作日誌。"""
    conn.execute(insert(AdminAuditLog).values(actor=actor[:48], action=action[:32], target=target[:64],
                                              detail=detail or {}, ip=ip[:64]))


def _tpl_dict(conn: Connection, code: str) -> dict | None:
    t = conn.execute(select(QuestionTemplate.__table__).where(QuestionTemplate.code == code)).mappings().first()
    return dict(t) if t else None


def generate(conn: Connection, template_code: str, n: int, llm: LLM | None = None, actor: str = "system",
             rng: random.Random | None = None, retries: int = 1) -> dict:
    """按模板生成 n 題（前期免審開時直接 approved，否則 pending）；校驗不通過的重試 retries 次後丟棄。返回 {created, failed, tokens, ids, errors}。"""
    from .models import Skill

    tpl = _tpl_dict(conn, template_code)
    llm = llm or deepseek_llm  # 運行時取模塊級函數（測試可替換）
    if tpl is None:
        raise KeyError(template_code)
    if not tpl["active"]:
        raise ValueError("模板已停用")
    if tpl["code"] in CITED_ONLY_TEMPLATES:
        raise ValueError("此模板只用於引用題導入（題內圖片須為本地引用素材），不用模型生成")
    n = max(1, min(n, MAX_GEN_PER_CALL))
    from . import budget, mediagen

    try:  # M4-2 預算保險絲
        budget.check(conn, "qbank")
    except budget.BudgetBlocked as e:
        raise ValueError(e.msg)
    skill_name = conn.execute(select(Skill.name).where(Skill.code == tpl["skill_code"])).scalar_one()
    used = set(conn.execute(select(Question.combo_key).where(Question.template_code == template_code)).scalars())
    out = {"created": 0, "failed": 0, "tokens": 0, "ids": [], "errors": []}
    for combo in pick_combos(tpl["variables"], n, used, rng):
        system, user = build_prompt(tpl, skill_name, combo)
        for attempt in range(retries + 1):
            try:
                content, tok, model = llm(system, user)
            except Exception as e:  # 網絡或解析錯誤：記錄後重試
                out["errors"].append(f"{type(e).__name__}")
                mediagen.record_usage(conn, "llm", "deepseek", "qbank", template_code, 0, 0, False, type(e).__name__)
                continue
            mediagen.record_usage(conn, "llm", model, "qbank", template_code, 1, tok, True)
            out["tokens"] += tok
            errs = validate(tpl["qtype"], content, tpl["skill_code"][:1], combo)
            if errs:
                out["errors"].append("；".join(errs))
                continue
            qid = conn.execute(insert(Question).values(
                template_code=template_code, skill_code=tpl["skill_code"], kind=tpl["kind"], qtype=tpl["qtype"],
                variables=combo, combo_key=combo_key(combo), content=content, **initial_review(),
                media_status="pending" if tpl["needs_media"] else "none", source="deepseek",
                gen_model=model[:48], gen_tokens=tok,
                practice_only=tpl["qtype"] in PRACTICE_QTYPES).returning(Question.id)).scalar_one()
            out["created"] += 1
            out["ids"].append(qid)
            break
        else:
            out["failed"] += 1
    audit(conn, actor, "qbank.generate", template_code,
          {"requested": n, "created": out["created"], "failed": out["failed"], "tokens": out["tokens"],
           "auto_approved": auto_approve_on()})
    return out


def _row(conn: Connection, qid: int) -> dict | None:
    r = conn.execute(select(Question.__table__).where(Question.id == qid)).mappings().first()
    return dict(r) if r else None


def review(conn: Connection, qid: int, action: str, actor: str, note: str = "", ip: str = "") -> dict:
    """審核：approve／reject（pending 時）、retire（approved 時）。非法轉換拋 ValueError，題目不存在拋 KeyError。"""
    q = _row(conn, qid)
    if q is None:
        raise KeyError(qid)
    new = TRANSITIONS.get((q["status"], action))
    if new is None:
        raise ValueError(f"狀態 {q['status']} 不能 {action}")
    conn.execute(update(Question).where(Question.id == qid).values(
        status=new, review_note=note[:500], reviewed_by=actor[:48], reviewed_at=datetime.now(timezone.utc)))
    audit(conn, actor, f"qbank.{action}", str(qid), {"from": q["status"], "to": new, "note": note[:500]}, ip)
    return question_view(_row(conn, qid))


def edit(conn: Connection, qid: int, content: dict, actor: str, ip: str = "") -> dict:
    """審核前修改題目內容（只限 pending）；按題型重新校驗，不通過拋 ValueError。"""
    q = _row(conn, qid)
    if q is None:
        raise KeyError(qid)
    if q["status"] != "pending":
        raise ValueError("只能修改待審核的題目")
    errs = validate(q["qtype"], content, q["skill_code"][:1], q["variables"])
    if errs:
        raise ValueError("；".join(errs))
    conn.execute(update(Question).where(Question.id == qid).values(content=content))
    audit(conn, actor, "qbank.edit", str(qid), {}, ip)
    return question_view(_row(conn, qid))


def get_question(conn: Connection, qid: int) -> dict | None:
    """讀一題（後台視圖）；不存在返回 None。"""
    q = _row(conn, qid)
    return question_view(q) if q else None


def question_view(q: dict) -> dict:
    """後台用的題目視圖（含答案要點；用戶端下發另做，見 M3-4）。"""
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in q.items()}


def list_questions(conn: Connection, status: str | None = None, template_code: str | None = None,
                   skill_code: str | None = None, limit: int = 20, offset: int = 0) -> dict:
    """後台題目列表（按 id 倒序）。"""
    t = Question.__table__
    cond = []
    if status:
        cond.append(t.c.status == status)
    if template_code:
        cond.append(t.c.template_code == template_code)
    if skill_code:
        cond.append(t.c.skill_code == skill_code)
    total = conn.execute(select(func.count()).select_from(t).where(*cond)).scalar_one()
    rows = conn.execute(select(t).where(*cond).order_by(t.c.id.desc()).limit(limit).offset(offset)).mappings()
    return {"total": total, "items": [question_view(dict(r)) for r in rows]}


def template_stats(conn: Connection) -> list[dict]:
    """各模板：基本信息、變量組合總數、各狀態題數、可下發題數（approved 且媒體就緒或不需媒體）。"""
    t = Question.__table__
    counts: dict[str, dict] = {}
    for code, st, ms, n in conn.execute(select(t.c.template_code, t.c.status, t.c.media_status, func.count())
                                        .group_by(t.c.template_code, t.c.status, t.c.media_status)):
        c = counts.setdefault(code, {s: 0 for s in STATUSES} | {"servable": 0})
        c[st] += n
        if st == "approved" and ms in ("none", "ready"):
            c["servable"] += n
    out = []
    for r in conn.execute(select(QuestionTemplate.__table__).order_by(QuestionTemplate.code)).mappings():
        total = 1
        for v in r["variables"].values():
            total *= len(v)
        out.append({"code": r["code"], "skill_code": r["skill_code"], "kind": r["kind"], "qtype": r["qtype"],
                    "title": r["title"], "time_limit_sec": r["time_limit_sec"], "needs_media": r["needs_media"],
                    "active": r["active"], "combos_total": total,
                    "counts": counts.get(r["code"], {s: 0 for s in STATUSES} | {"servable": 0})})
    return out
