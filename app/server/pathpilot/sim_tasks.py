# 用途：M16 動態操作模擬題（2026-12-13，用戶：考試界面太單一，希望有動態操作模擬、能沉浸）。
#       各種模擬器，全部由程序出題和判分，不調用任何模型（模型欠費時照常可用）：
#       bench   萬用表排故（C0-1）：看原理圖、用紅黑表筆量電壓／電阻，找出故障元件和故障類型；讀數由服務端解電路得出。
#       poster  海報排版（A0-2）：拖動、調字號、換顏色，把亂的版面改到符合規範；按邊距、重疊、對比度、對齊、層級、分組判分。
#       timeline 口播粗剪（B0-1）：刪口誤和重複、排順序、配補充畫面；按保留片段、順序、時長、畫面對位判分。
#       light   布光（B0-4，M16-4）：拖三盞燈的位置、調高度／功率／柔硬，按客戶要求布光；物理模型和判分在 sim_light.py。
#       pcb     PCB 佈線（C0-2，M17-12b）：雙層板上畫線、打過孔、選電容位置，按規格判分；見 sim_pcb.py。
#       fw      固件調試（C0-3，M17-12b）：配引腳、消抖、狀態轉移表、PWM 和 ADC 數值，可在虛擬板上按鍵試運行；見 sim_fw.py。
#       cad     外殼建模（C0-4，M17-12b）：看電路板圖紙填拉伸、抽殼、螺絲柱、開口的尺寸，按實際幾何算間隙；見 sim_cad.py。
#       qc      AI 圖質檢（A1-3，M17-12b）：對照實物參考圖，點出 AI 產品圖的失真位置和類型，判斷能否交付；見 sim_qc.py。
#       shot    AI 鏡頭驗收（B1-4，M17-12b）：逐幀檢查短鏡頭，標出瑕疵的位置和類型，決定截取哪段或重做；見 sim_shot.py。
#       matte   摳圖合成（A0-1，M17-12b）：選機位對的照片，用鋼筆點描邊摳圖，放進場景配大小、光向、色調和影子；見 sim_matte.py。
#       listing 電商主圖（A0-3，M17-12b）：按平台規範、產品資料和買家數據做搜索主圖、白底圖和詳情頁前三屏；見 sim_listing.py。
#       tone    調色與裁切（A0-4，M17-12b）：拉直照片、對照樣片調色，裁封面和橫幅並選標題顏色；見 sim_tone.py。
#       caption 字幕與混音（B0-2，M17-12b）：自動字幕對準聲音、改錯字、避開平台遮擋，再拉平人聲、壓低音樂、做到平台響度；見 sim_caption.py。
#       story   腳本與分鏡（B0-3，M17-12b）：按評論和產品資料選開頭、賣點、結尾，給六格挑拍得到的畫面、取景和定秒數；見 sim_story.py。
#       recap   數據復盤（B0-5，M17-12b）：看留存曲線找掉點、按平時水平找出偏低的一步，選原因、證據、改法並定驗證辦法；見 sim_recap.py。
#       retouch AI 初稿修圖（A1-2，M17-12b）：框選瑕疵選修法、把貼上的實物照片調到一致、放品牌標誌和「AI 生成」標識；見 sim_retouch.py。
#       draft   AI 腳本把關（B1-1，M17-12b）：把給 AI 的要求寫清楚，再逐句審改 AI 寫的分鏡初稿、調好秒數；見 sim_draft.py。
#       dub     一鍵成片把關（B1-2，M17-12b）：按客戶要求選設定，聽出 AI 配音讀錯的地方重做、改字幕、換畫面、調語速；見 sim_dub.py。
#       motor   電機調參（C1-4，M17-12b／M16-4）：算編碼器計數、看方向、定輸出上限，調 P、I、D 看曲線，再設軟限位、斷線停機和急停；見 sim_motor.py。
#       aifw    AI 固件把關（C1-1，M17-12b）：逐行核對 AI 寫的固件、換掉有問題的寫法、試運行，再挑上板用例；見 sim_aifw.py（代碼由 mini_c.py 真的跑）。
#       edge    端側 AI 部署（C1-2，M17-12b）：讓攝像頭畫面和訓練時一致，選模型和量化，燒錄試跑並定報警門檻；見 sim_edge.py（分數由真的小網絡跑出，tools/exam_art/edge_build.py）。
#       gauge   零件檢測台（C1-3，M17-12b）：校準稱重、濾波、標定相機、調光線和門檻，跑一批零件並用卡尺複核；見 sim_gauge.py（照片由 tools/exam_art/gauge_build.py 畫出並逐張量過）。
#       api     接口排障（D0-3，M17-3b）：按文檔把請求調通，定重試和防重複，給 AI 開工具權限和校驗規則；見 sim_api.py（formal=False：只進訓練場）。
#       agent   智能體把關（D1-2，M17-3b）：看運行記錄找出第一個錯步和原因，再定上限和權限，用一晚的任務試跑；見 sim_agent.py（formal=False）。
#       swap    機房換件（E0-1，M17-8）：看遠程管理記錄找出壞的內存、硬盤或電源，核對機器、選備件、按規程更換，該停的停下上報；見 sim_swap.py。
#       rack    機櫃布線（E0-2，M17-8）：算空間、承重和供電選位置，按布線單接線、壓水晶頭，看鏈路燈和收光讀數排故障；見 sim_rack.py（formal=False）。
#       sql     SQL 取數（F0-2，M17-9）：在模擬網店的四張表上自己寫查詢，換一批數據再判一次；見 sim_sql.py（查詢在 sql_box.py 子進程裡執行，formal=False）。
#       dash    看板把關（F0-4，M17-9）：對照源數據，改好 AI 做的看板：圖表類型、縱軸、單位、標題、數字和沒過完的月份；見 sim_dash.py（formal=False）。
#       ui      界面把關（G0-4，M17-11）：找出並改好 AI 做的手機界面：對比度、點擊區、只靠顏色、讀屏名稱、大字被切；見 sim_ui.py（formal=False）。
#       aiui    AI 頁面驗收（G1-3，M17-11）：對照需求改好 AI 做的一頁：編造的功能和數字、不統一的按鈕、用錯的組件、漏掉的狀態；見 sim_aiui.py（formal=False）。
#       正式題：qtype=sim_task，content={"sim":…}，參數由作答 id 用密鑰派生（每人每次不同，猜不到）；只能交 1 次。
#       練習：無狀態，參數由隨機 token 用密鑰派生；不登錄可玩、不限次數、不寫庫、不計驗證。
#       練習分 3 關（M16-5b）：1 入門、2 進階（＝正式題和今日挑戰的難度）、3 高手；關卡寫在 token 裡，舊 token 不帶關卡＝第 2 關。
#       作答中不下發答案；bench 的故障只存在服務端，前端只能逐次測量。
# 用法（建題上架，冪等）：cd app/server && .venv/bin/python -m pathpilot.sim_tasks
from __future__ import annotations

import hashlib
import hmac
import math
import random
import re
import secrets
from datetime import date

from sqlalchemy import exists, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from . import attempts as att
from . import progress, sim_agent, sim_aifw, sim_aiui, sim_api, sim_cad, sim_caption, sim_dash, sim_draft, sim_dub, sim_edge, sim_fw, sim_gauge, sim_light, sim_listing, sim_matte, sim_motor, sim_pcb, sim_qc, sim_rack, sim_recap, sim_retouch, sim_shot, sim_sql, sim_story, sim_swap, sim_tone, sim_ui
from .config import get_settings
from .models import Question, QuestionTemplate, TestAttempt

QTYPE = "sim_task"
ACTS_MAX = 60      # 每次作答最多測量次數
ACTS_LIMIT = 8     # 高手關每塊板的測量次數上限（超過即不過關）
N_BOARDS = 2       # bench 正式題的電路板數
# M17-12d（2026-12-20）：原是正式題，純 AI 基線測出最強模型 8 局全過（通過線無法再高），改為只開訓練場；seed() 會把已入庫的題轉為練習題。
# story（B0-3）直接給主體外框時也全過；自己看圖時第 2 關 1／8、第 3 關 0／8（錯在取景），所以仍是正式題，用第 3 關
# dub（B1-2）模型不用聽也過 6／8：AI 原配音和可選讀法是同一批音檔，秒數一樣，一比就知道 AI 讀的是哪一種；要再作正式題得先換掉這個做法
# M17-12e（2026-12-20）：看圖類用 dev/measure/sim_eye.py 測（模型自己看圖、放大、預覽、改）。formal_level＝正式題用第幾關（默認 2）：第 2 關 AI 能過一部分、第 3 關過不了的，
# 正式題改用第 3 關，關卡記在題目 content["level"]
AI_PASS = {"best": 1.0, "model": "qwen4-max", "runs": 8, "passed": 8, "at": "2026-12-20"}
SIMS = {
    "bench": {"skill": "C0-1", "title": "万用表排故", "sec": 900, "scene": "bench", "formal": False, "baseline": AI_PASS,
              "stem": "两块电路板坏了。看原理图，用万用表测量，找出每块板的故障元件和故障类型。每块板只有一处故障。"},
    "poster": {"skill": "A0-2", "title": "抢救一张海报", "sec": 600, "scene": "studio", "formal": False, "baseline": AI_PASS,
               "stem": "这张海报的版面乱了，客户在等。拖动文字、调整字号和颜色，改到符合下面的规范。"},
    "timeline": {"skill": "B0-1", "title": "口播粗剪", "sec": 600, "scene": "edit", "formal": False, "baseline": AI_PASS,
                 "stem": "素材顺序被打乱，还混着口误和重复的片段。剪成一条通顺的口播，并给指定的句子配上补充画面。"},
    # since＝進入今日挑戰輪換的日期（新訓練次日起輪換，避免上線當天換題）
    "light": {"skill": "B0-4", "title": "棚拍布光", "sec": 720, "scene": "edit", "since": date(2026, 12, 14), "formal": False, "baseline": {**AI_PASS, "passed": 7},
              "stem": "三盏灯都摆错了，客户在等开拍。拖动灯的位置，调高度、功率和灯光软硬，布出客户要的光。"},
    "pcb": {"skill": "C0-2", "title": "PCB 布线", "sec": 900, "scene": "bench", "since": date(2026, 12, 14), "formal": False, "baseline": AI_PASS,
            "stem": "这块双层板还没有走线。放好去耦电容，把每个网络连通，做到下面的规格，再送去打样。"},
    "fw": {"skill": "C0-3", "title": "调通控制板", "sec": 900, "scene": "bench", "since": date(2026, 12, 14), "formal": False, "baseline": AI_PASS,
           "stem": "这块灯控板的程序还没调好：按键乱触发，灯也不听话。看接线和波形，把程序改到符合客户需求。可以随时按板上的按键试运行。"},
    "cad": {"skill": "C0-4", "title": "给电路板做外壳", "sec": 900, "scene": "bench", "since": date(2026, 12, 14), "formal": False, "baseline": AI_PASS,
            "stem": "这块电路板还没有外壳。看懂图纸，把尺寸换算好，做一个刚好装得下它的外壳，再送去打印。"},
    "qc": {"skill": "A1-3", "title": "AI 图质检", "sec": 900, "scene": "studio", "since": date(2026, 12, 14), "formal_level": 3,
           "stem": "这批产品图是 AI 生成的，马上要上架。对照实物参考图逐张检查，点出失真的地方并选类型；没问题的图就选“可以交付”。"},
    "shot": {"skill": "B1-4", "title": "AI 镜头验收", "sec": 720, "scene": "edit", "since": date(2026, 12, 15), "formal": False, "baseline": {**AI_PASS, "passed": 4},
             "stem": "这批镜头是 AI 生成的，等着剪进成片。逐帧检查，标出瑕疵出现的位置和类型，再决定截取哪一段用，或者整条重做。"},
    "matte": {"skill": "A0-1", "title": "抠图合成", "sec": 900, "scene": "studio", "since": date(2026, 12, 15), "formal_level": 3,
              "stem": "客户要把棚拍的产品放进场景照里。挑一张角度对的照片，把产品抠干净，再配好大小、光线、色调和影子，让它看起来本来就在那里。"},
    "listing": {"skill": "A0-3", "title": "做一套电商主图", "sec": 900, "scene": "studio", "since": date(2026, 12, 15), "formal": False, "baseline": AI_PASS,
                "stem": "新品今天要上架。看买家数据和产品资料，选对卖点，按平台规范做好搜索主图、白底图和详情页前三屏。规范和产品资料都是模拟的。"},
    "tone": {"skill": "A0-4", "title": "救回一张照片", "sec": 720, "scene": "studio", "since": date(2026, 12, 15), "formal": False, "baseline": {**AI_PASS, "passed": 7},
             "stem": "这张照片拍歪了，颜色也不对，桌上还有杂物。拉直它，把颜色调到和样片一致，再裁一张封面和一张横幅。"},
    "caption": {"skill": "B0-2", "title": "字幕和混音", "sec": 900, "scene": "edit", "since": date(2026, 12, 15), "formal": False, "baseline": AI_PASS,
                "stem": "这条带货短片明天要发，字幕是自动生成的，声音也没混过。把字幕对准、改对、放好，再把人声和音乐调到能发布。建议戴耳机。产品和平台要求都是模拟的。"},
    "story": {"skill": "B0-3", "title": "写脚本、画分镜", "sec": 900, "scene": "edit", "since": date(2026, 12, 15), "formal_level": 3,
              "stem": "客户要一条十几秒的带货短片，明天开拍。看评论和产品资料写好脚本，再给六格分镜挑画面、取景、定时长，最后试播一遍。产品和评论都是模拟的。"},
    "recap": {"skill": "B0-5", "title": "数据复盘", "sec": 900, "scene": "edit", "since": date(2026, 12, 15), "formal": False, "baseline": AI_PASS,
              "stem": "这条带货短片卖得比平时差，团队等着你复盘。找出观众在哪里离开、哪一步比平时低，再定怎么改、怎么验证。账号和数据都是模拟的。"},
    "retouch": {"skill": "A1-2", "title": "修好 AI 初稿", "sec": 900, "scene": "studio", "since": date(2026, 12, 15),
                "stem": "这张产品图是 AI 出的初稿，客户明天要发。对照实物找出瑕疵，框出来选对修法，再把颜色调一致，放好品牌标志和“AI 生成”标识。产品和品牌都是模拟的。"},
    "draft": {"skill": "B1-1", "title": "AI 脚本把关", "sec": 900, "scene": "edit", "since": date(2026, 12, 15), "formal": False, "baseline": AI_PASS,
              "stem": "客户要一条带货短片，脚本先让 AI 写。把要求写清楚，再逐句检查它的初稿：改掉有问题的台词和画面，调好每格秒数，没问题的别乱动。产品、评论和 AI 初稿都是模拟的。"},
    "dub": {"skill": "B1-2", "title": "一键成片把关", "sec": 900, "scene": "edit", "since": date(2026, 12, 15), "formal": False, "baseline": {**AI_PASS, "passed": 6},
            "stem": "客户要一条带货短片，用一键成片来做：配音、字幕、画面都由 AI 配好。先按客户的要求选设定，再逐句听、逐句看，把读错的、写错的、配错的改好，没问题的别乱动。这道题要听声音，请戴耳机或打开音量。产品和 AI 出的片子都是模拟的。"},
    "motor": {"skill": "C1-4", "title": "调稳一条机械臂", "sec": 900, "scene": "bench", "since": date(2026, 12, 15), "formal": False, "baseline": {**AI_PASS, "runs": 7, "passed": 7},
              "stem": "这条机械臂刚装好，还没调过。先算编码器计数、看方向、定输出上限，再调 P、I、D，让它又快又稳地走到三个角度，最后设好安全保护。设备和数值都是模拟的。"},
    "aifw": {"skill": "C1-1", "title": "AI 固件把关", "sec": 900, "scene": "bench", "since": date(2026, 12, 15), "formal": False, "baseline": AI_PASS,
             "stem": "这份固件是 AI 写的，它说都测过了，客户等着量产。对照需求和器件资料逐行核对，改掉有问题的写法，试运行确认，再选出上板必测的用例。设备和 AI 初稿都是模拟的。"},
    "edge": {"skill": "C1-2", "title": "把 AI 装进小设备", "sec": 900, "scene": "bench", "since": date(2026, 12, 15), "formal": False, "baseline": AI_PASS,
             "stem": "模型在电脑上认得很准，现在要装进一块小小的单片机。先让摄像头的画面和训练时一致，再选装得下的模型，烧录试跑，定好报警门槛。识别结果由真的小模型跑出来，画面、设备和速度是模拟的。"},
    "gauge": {"skill": "C1-3", "title": "调准一台检测台", "sec": 900, "scene": "bench", "since": date(2026, 12, 15), "formal": False, "baseline": {**AI_PASS, "runs": 6, "passed": 6},
              "stem": "这台检测台又称重又拍照，现在却什么都判不准。先校准称重、挡掉跳点和震动，再标定相机、选对光线和门槛，最后跑一批零件，拿不准的用卡尺复核。零件、照片和读数都是模拟的。"},
    # formal=False：只開訓練場。2026-12-14 用 dev/measure/sim_ai.py 測過純 AI 基線：agent 各模型都能過，api 最強的思考模型 6 道全滿分，
    # 沒有通過線能高於基線，所以不出正式題（用戶 2026-12-06：通過線須高於純 AI 基線）
    "api": {"skill": "D0-3", "title": "把接口接通", "sec": 900, "scene": "bench", "since": date(2026, 12, 15), "formal": False,
            "stem": "一个小程序要把订单交给外部接口办理，现在一直报错。先按文档把请求改通，再定好出错时怎么办，跑完一晚上的订单，最后给 AI 开工具权限、定校验规则。接口、订单和客人都是模拟的。"},
    "agent": {"skill": "D1-2", "title": "管住一个智能体", "sec": 900, "scene": "studio", "since": date(2026, 12, 15), "formal": False,
              "stem": "一个智能体在替人办事：读来信、核对单子、付款、回信。先看它的运行记录，找出它在哪一步做错了；再给它定好上限和权限，让它一晚上既办得完事，又闯不了祸。智能体按固定规则行动，不是真的大模型；客人、单子和账户都是模拟的。"},
    "swap": {"skill": "E0-1", "title": "给服务器换件", "sec": 900, "scene": "bench", "since": date(2026, 12, 15), "formal": False,
             "stem": "机房来了两张告警工单。看远程管理页的记录，找出坏的部件，核对机器，选对备件，按规程换好，再确认一切正常。别拔错，也别让业务停下来。机房、设备和工单都是模拟的。"},
    "rack": {"skill": "E0-2", "title": "给机柜布线", "sec": 900, "scene": "bench", "since": date(2026, 12, 15), "formal": False,
             "stem": "一台新服务器要上架。先算好空间、承重和供电，选对机柜和位置，再按布线单接好五条线，压好水晶头。最后测试链路，有一条光纤不通，找出原因。机房、设备和读数都是模拟的。"},
    # 選擇題以外的正式題用現場上機題；這一項文字題 AI 很可能全對，只作練習
    "sql": {"skill": "F0-2", "title": "用 SQL 查数", "sec": 1200, "scene": "studio", "since": date(2026, 12, 20), "formal": False,
            "stem": "一家网店等着你报数。看懂四张表，写查询、运行、核对结果，回答三个问题。其中一题有 AI 写好的查询，跑得通，但数不对，把它改对。店铺、客人和订单都是模拟的。"},
    "dash": {"skill": "F0-4", "title": "给看板挑错", "sec": 900, "scene": "studio", "since": date(2026, 12, 20), "formal": False,
             "stem": "AI 做好了一块经营看板，老板十分钟后要看。逐张对照源数据，找出会让人看错的地方，改图表、改数字、改标题，没问题的别乱动。店铺和数据都是模拟的。"},
    "ui": {"skill": "G0-4", "title": "把界面改到人人能用", "sec": 900, "scene": "studio", "since": date(2026, 12, 21), "formal": False,
           "stem": "AI 做好了一页手机界面，今晚上线。有人看不清、点不准、分不出颜色。逐处检查，改好有问题的地方。没问题的别动，改了就要重新测试。页面是模拟的。"},
    "aiui": {"skill": "G1-3", "title": "验收 AI 做的页面", "sec": 900, "scene": "studio", "since": date(2026, 12, 21), "formal": False,
           "stem": "AI 按需求做好了一页手机界面，看起来很完整。对照需求和设计规则逐处检查，把正常、内容很长、没有内容、加载失败四种情况都看一遍，改好有问题的地方。没问题的别动。页面是模拟的。"},
}

# 訓練場關卡：關卡 → (名稱, 一句說明, 開局題面)
LEVELS = {
    "bench": {1: ("入门", "只有断开类故障", "这块电路板有一个元件断开了。用万用表测量，找出断在哪里。"),
              2: ("进阶", "断开、短路、阻值偏大都会出现", "这块电路板坏了，只有一处故障。用万用表测量，找出故障元件和故障类型。"),
              3: ("高手", "两块板，每块最多测 8 次", "两块电路板坏了，每块只有一处故障。每块板最多测 8 次，而且不能带电测电阻，先想好再量。")},
    "poster": {1: ("入门", "颜色字号已调好，只摆位置", "颜色和字号已经调好，但位置全乱了。拖动文字，摆到符合下面的规范。"),
               2: ("进阶", "位置、字号、颜色都要改", SIMS["poster"]["stem"]),
               3: ("高手", "规范更严，要全部做到", "这位客户要求很严：对比度更高、颜色更少、对齐更准，下面的规范必须全部做到。")},
    "timeline": {1: ("入门", "剪掉 1 条废片，排好顺序", "素材顺序被打乱，还混进了一条废片。剪掉它，把剩下的排成一条通顺的口播。"),
                 2: ("进阶", "3 条废片，还要配画面", SIMS["timeline"]["stem"]),
                 3: ("高手", "混进别的视频的素材，时长卡得紧", "素材里混进了别的视频的片段和画面。剪干净、排好顺序、配准画面，下面的要求必须全部做到。")},
    "light": {1: ("入门", "只调主灯", "辅灯和轮廓灯已经架好，只差主灯。把主灯摆到位，调好高度、功率和软硬。"),
              2: ("进阶", "三盏灯都要调", SIMS["light"]["stem"]),
              3: ("高手", "没有测光表，要全部做到", "测光表坏了。靠功率和距离推算亮度，布好三盏灯，下面的要求必须全部做到。")},
    "pcb": {1: ("入门", "3 个网络，电容已放好", "这块板只有 3 个网络，电容已经放好。把相同颜色的焊盘连起来，线宽要够。"),
            2: ("进阶", "4 个网络，自己放电容，避开天线", SIMS["pcb"]["stem"]),
            3: ("高手", "没有飞线提示，限线长和过孔", "没有飞线提示，信号线要短，过孔要少。放好电容、布完线，下面的规格必须全部做到。")},
    "fw": {1: ("入门", "一个按键管开关灯", "按一下开灯，再按一下关灯，但现在按键乱触发。看接线和波形，把程序调好。"),
           2: ("进阶", "短按、长按、两档亮度", SIMS["fw"]["stem"]),
           3: ("高手", "没有串口日志，加低电量保护", "串口坏了，看不到日志。除了按键和亮度，还要做无人操作和低电量保护，下面的需求必须全部做到。")},
    "cad": {1: ("入门", "只定外形和螺丝柱的位置", "壁厚和高度已经定好。看图纸，算出外壳的长宽和四根螺丝柱的位置，让电路板刚好放得进去。"),
            2: ("进阶", "高度、壁厚、插座开口都要算", SIMS["cad"]["stem"]),
            3: ("高手", "两个开口，不能试装", "这一关不能把电路板放进去试装，全靠图纸算。做出带两个开口的外壳，下面的要求必须全部做到。")},
    "qc": {1: ("入门", "一张图，告诉你有几处失真", "这张产品图是 AI 生成的，里面有 3 处失真。对照实物参考图，把它们找出来并选对类型。"),
           2: ("进阶", "三张图，可能有一张没问题", SIMS["qc"]["stem"]),
           3: ("高手", "没有核对清单，一处都不能漏", "这次只有实物参考图，没有核对清单。三张图逐张检查，失真要全部找出来，不能误标。")},
    "shot": {1: ("入门", "一个镜头，告诉你有几处瑕疵", "这个 AI 镜头里有 2 处瑕疵。播放并逐帧检查，标出来，再截出一段干净的画面。"),
             2: ("进阶", "三个镜头，有的要重做", SIMS["shot"]["stem"]),
             3: ("高手", "瑕疵一闪而过，没有核对清单", "瑕疵最短只有 0.3 秒，也没有核对清单。三个镜头逐帧检查，全部标对，再决定截取还是重做。")},
    "matte": {1: ("入门", "只抠一个瓶子，摆好位置和大小", "把瓶子从灰色背景里抠出来，放到场景里的空桌面上，大小要和旁边的白瓷罐成比例。光线、色调和影子已经调好。"),
              2: ("进阶", "选照片、抠把手、配光影", SIMS["matte"]["stem"]),
              3: ("高手", "误差更小，要全部做到", "这位客户会放大看边缘。抠图、大小、光线、色调和影子，下面的要求必须全部做到。")},
    "listing": {1: ("入门", "只做搜索主图，颜色已配好", "给新品做一张搜索主图。选对主卖点，把产品和文字摆到合适的位置和大小，避开平台会挡住的地方。"),
                2: ("进阶", "主图、白底图、详情页一整套", SIMS["listing"]["stem"]),
                3: ("高手", "没有遮挡预览，数据要自己合并", "没有遮挡预览和字号提示，买家的问题也要自己归类合并。整套图的每一项要求都必须做到。规范和产品资料都是模拟的。")},
    "tone": {1: ("入门", "颜色已调好，只拉直和裁封面", "颜色已经调好，但照片拍歪了，桌上还有杂物。把它拉直，再裁一张构图好看的封面。"),
             2: ("进阶", "调色、封面、横幅都要做", SIMS["tone"]["stem"]),
             3: ("高手", "没有取色读数和辅助线，要全部做到", "这次没有取色读数，也没有三分线，全靠眼睛。颜色、封面和横幅，下面的要求必须全部做到。")},
    "caption": {1: ("入门", "声音已混好，只对字幕时间", "声音已经混好，但自动字幕和说话对不上。边听边看波形，把每句字幕对准。"),
                2: ("进阶", "对时、改错字、放位置、混音", SIMS["caption"]["stem"]),
                3: ("高手", "没有波形和分项读数，要全部做到", "这次看不到波形，也没有分项读数，要靠耳朵和单独播放来判断。字幕和声音，下面的要求必须全部做到。")},
    "story": {1: ("入门", "画面已配好，只写脚本", "画面和时长会自动配好。看评论和产品资料，选出开头、三个卖点和结尾，再试播一遍。"),
              2: ("进阶", "脚本、画面、取景、时长都要定", SIMS["story"]["stem"]),
              3: ("高手", "没有遮挡和秒数提示，要全部做到", "取景时看不到平台会挡住哪里，也不告诉你每句要说多久，要靠试播判断。买家的问题要自己归类合并。下面的要求必须全部做到。")},
    "recap": {1: ("入门", "只看留存曲线，找一处掉点", "这条短片有一处掉点：观众走得比平时快。拖动时间线对照画面和台词，把它标出来，再选原因和改法。"),
              2: ("进阶", "曲线、各步数据、改法和验证", SIMS["recap"]["stem"]),
              3: ("高手", "两处掉点，数据要自己挑、自己算", "这次没有平时的曲线，也不给算式，有的视频还不能拿来比。两处掉点和偏低的一步都要找对，下面的要求必须全部做到。")},
    "retouch": {1: ("入门", "3 处瑕疵，只修图", "这张 AI 初稿有 3 处瑕疵。对照实物照片找出来，框住它，选对修法。"),
                2: ("进阶", "修瑕疵、调颜色、放品牌", SIMS["retouch"]["stem"]),
                3: ("高手", "不告诉有几处，没有核对清单", "这次不告诉你有几处瑕疵，也没有核对清单，全靠对照实物。修图、调色、品牌标志和标识，下面的要求必须全部做到。")},
    "draft": {1: ("入门", "要求已写好，只审台词", "这份分镜初稿是 AI 写的，有 3 句台词有问题。对照评论和产品资料找出来，选对理由，换成能用的一句。"),
              2: ("进阶", "写要求、审台词和画面、调秒数", SIMS["draft"]["stem"]),
              3: ("高手", "问题更多，没有秒数提示，要全部做到", "这次 AI 犯的错更多，也不告诉你每句要说多久，买家的问题要自己归类合并。写要求、审初稿、调秒数，下面的要求必须全部做到。")},
    "dub": {1: ("入门", "设定和画面已配好，只查配音和字幕", "这条片子是 AI 一键做出来的，有 2 句配音读错了，2 条字幕要改。请打开声音，逐句听、逐句看，改到能发布。"),
            2: ("进阶", "选设定、查配音和字幕、换画面、调语速", SIMS["dub"]["stem"]),
            3: ("高手", "问题更多，看不到定稿文案，要全部做到", "这次看不到定稿文案，只能靠耳朵听、对照产品资料，AI 犯的错也更多。设定、配音、字幕、画面、时长，下面的要求必须全部做到。请打开声音。")},
    "motor": {1: ("入门", "编码器和上限已配好，只调 P、I、D", "机械臂已经接好线，但动作又慢又停不准。调 P、I、D，运行看曲线，让它稳稳停在三个角度上。设备和数值都是模拟的。"),
              2: ("进阶", "上电检查、空载带载都要稳、安全设置", SIMS["motor"]["stem"]),
              3: ("高手", "多一级同步带，没有读数，还会被推一下", "这次多了一级同步带，没有读数，只能自己看曲线；手臂停稳后还会被人推一下，要能自己回来。下面的要求必须全部做到。设备和数值都是模拟的。")},
    "aifw": {1: ("入门", "告诉你有 2 行不对", "这份固件是 AI 写的，有 2 行不对。对照需求和器件资料找出来，换成对的写法，再试运行确认。设备和 AI 初稿都是模拟的。"),
             2: ("进阶", "不告诉有几行，还要选上板用例", SIMS["aifw"]["stem"]),
             3: ("高手", "错得更多，有的运行几十天才出现，没有串口记录", "这次 AI 犯的错更多，有的要连续运行很久才会出现，也没有串口记录，只能看波形。代码和上板用例，每一项都必须做到。设备和 AI 初稿都是模拟的。")},
    "edge": {1: ("入门", "模型已装好，只对画面和定门槛", "模型已经装进设备，可是什么都认不对。让摄像头的画面和训练时一致，再试跑，定好报警门槛。识别结果由真的小模型跑出来，画面和设备是模拟的。"),
             2: ("进阶", "还要选模型、量化和校准照片", SIMS["edge"]["stem"]),
             3: ("高手", "训练资料不全，试跑也不帮你数", "这次训练的人没有把处理方法写全，要自己试出来；试跑只给每段的分数，漏报和误报要自己数，反应也要更快。下面的要求必须全部做到。识别结果由真的小模型跑出来，画面、设备和速度是模拟的。")},
    "gauge": {1: ("入门", "称重和比例已调好，只看照片", "相机拍下了零件，机器却分不清零件和皮带。选对光线，定好门槛和缺口上限，让量出来的结果和卡尺一致。零件和照片都是模拟的。"),
              2: ("进阶", "校准称重、标定相机，再跑一批", SIMS["gauge"]["stem"]),
              3: ("高手", "不算误差、不提示对错，要全部做到", "这次不帮你算误差，也不告诉你试样判对没有，读数和卡尺要自己对。一批零件更多，复核的次数却一样。下面的要求必须全部做到。零件、照片和读数都是模拟的。")},
    "api": {1: ("入门", "只改请求，看返回调通", "这个请求发出去一直报错。对照接口文档改，看返回内容找原因。返回成功也别急着收工，先核对回执。接口和订单都是模拟的。"),
            2: ("进阶", "还要定重试办法、工具权限和校验规则", SIMS["api"]["stem"]),
            3: ("高手", "报错不说原因，要全部做到", "这次报错只说数据有误，不告诉你是哪一项；AI 的输出对不对，也要自己看。请求、重试、工具权限和校验规则，下面的要求必须全部做到。接口、订单和客人都是模拟的。")},
    "agent": {1: ("入门", "只看运行记录，3 份里 2 份有问题", "智能体说这 3 件事都办好了，其实有 2 件出了问题。逐份看它的运行记录，点出第一个做错的步骤，再选原因。记录、单子和账户都是模拟的。"),
              2: ("进阶", "还要定上限和权限，用昨晚的任务试跑", SIMS["agent"]["stem"]),
              3: ("高手", "记录更多，试跑不告诉你实际结果，要全部做到", "这次试跑只给你经过，钱付对没有、有没有泄露资料，都要自己看。记录和设置，下面的要求必须全部做到。智能体按固定规则行动，不是真的大模型；客人、单子和账户都是模拟的。")},
    "swap": {1: ("入门", "一张工单，告诉你坏的是哪个", "这台服务器有一个部件坏了，可以不关机更换。核对机器，选对备件，换好后再确认一次。机房、设备和工单都是模拟的。"),
             2: ("进阶", "两张工单，有一张要关机换内存", SIMS["swap"]["stem"]),
             3: ("高手", "三张工单，有一张不该动手", "三张告警工单，指示灯都不亮了，只能看记录。其中一张现在不该动手，要停下上报。下面的规程必须全部做到。机房、设备和工单都是模拟的。")},
    "rack": {1: ("入门", "机器已上架，只接一条网线、一条光纤", "服务器已经上架，电源也接好了。按布线单接好一条网线和一条光纤：选对端口、模块、线材和线长，走对线槽，贴好标签。机房、设备和读数都是模拟的。"),
             2: ("进阶", "选位置、接五条线、压水晶头、排一处故障", SIMS["rack"]["stem"]),
             3: ("高手", "只看型号和外皮印字，两条光纤都不通", "这次模块只写型号，线材只有外皮印字，也不告诉你需要多长的线，两条光纤还都不通。对端的水晶头是卡扣朝上拍的，看清楚再压。下面的要求必须全部做到。机房、设备和读数都是模拟的。")},
    "sql": {1: ("入门", "只查一张订单表，两个问题", "网店老板要两个数。看懂订单表，写查询、运行，再和财务给的数核对。可以点按钮插入表名和关键字，不用全部手打。店铺、客人和订单都是模拟的。"),
            2: ("进阶", "要连接几张表，还要改对 AI 写的查询", SIMS["sql"]["stem"]),
            3: ("高手", "四个问题，没有提示，也没有核对数", "这次有四个问题，没有提示，也没有财务的数可以核对，要自己想办法验证。其中一题有 AI 写好的查询，数不对。四题都要做对。店铺、客人和订单都是模拟的。")},
    "dash": {1: ("入门", "三张图，告诉你有两处问题", "AI 做了三张图，有两处会让人看错。对照源数据找出来，改好它。改的时候图会马上重画。店铺和数据都是模拟的。"),
             2: ("进阶", "五张卡片，标题和关键数字也要查", SIMS["dash"]["stem"]),
             3: ("高手", "六张卡片，规范不再列出，源数据要自己合并", "这次不列看板规范，也不告诉你有几处问题。源数据没有合计，要自己相加，订单还要减去取消的。六张卡片都要改对，没问题的别乱动。店铺和数据都是模拟的。")},
    "ui": {1: ("入门", "四处，告诉你有三个问题", "AI 做好了一页手机界面，有三处会让人看不清、点不准或看不懂。点一处，改好它，页面会马上变。没问题的别动。页面是模拟的。"),
           2: ("进阶", "七处，有的不止一个问题", SIMS["ui"]["stem"]),
           3: ("高手", "八处，规范不再列出，字还压在照片上", "这次不列规范，也不告诉你有几处问题。客户要求：对比度达到 WCAG 的 AA 级；能点的地方至少 44×44，相邻的至少隔 8；看不见屏幕、分不清颜色、调大字号的人都能用。没问题的别动。页面是模拟的。")},
    "aiui": {1: ("入门", "四处，告诉你有三个问题", "AI 按需求做好了一页手机界面，有三处不对。对照需求，点一处，改好它。记得看看没有内容时的样子。没问题的别动。页面是模拟的。"),
             2: ("进阶", "七处，四种情况都要看", SIMS["aiui"]["stem"]),
             3: ("高手", "八处，规则不再列出，还要选对组件", "这次不列规则，也不告诉你有几处问题。按钮圆角统一 12，一页只有一个实心按钮，其余按需求和常见做法判断。四种情况都要看。没问题的别动。页面是模拟的。")},
}
TOP = 3


def _seed(tag: str) -> int:
    key = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return int.from_bytes(hmac.new(key, f"sim:{tag}".encode(), hashlib.sha256).digest()[:8], "big")


# ================ bench：電路求解與故障 ================

# 節點：0=GND 1=TP1 2=TP2 3=TP3 4=TP4 5=TP5 6=TP6
PARTS = {"F1": (1, 2), "S1": (2, 3), "R1": (3, 4), "D1": (4, 5), "W1": (5, 0), "R2": (3, 6), "R3": (6, 0)}
PART_NAME = {"F1": "保险丝 F1", "S1": "开关 S1", "R1": "电阻 R1", "D1": "指示灯 D1", "W1": "D1 到地的导线 W1", "R2": "电阻 R2", "R3": "电阻 R3"}
FAULT_NAME = {"open": "开路（断开）", "short": "短路", "drift": "阻值明显偏大"}
FAULTS = [("F1", "open"), ("S1", "open"), ("R1", "open"), ("R1", "drift"), ("D1", "open"), ("D1", "short"),
          ("W1", "open"), ("R2", "open"), ("R2", "drift"), ("R3", "open"), ("R3", "short")]
OPEN, SHORT, VF, RD, METER = 1e12, 0.1, 2.0, 12.0, 1e7


def _solve(m: list[list[float]], b: list[float]) -> list[float]:
    """高斯消元（列主元）。"""
    n = len(b)
    a = [row[:] + [b[i]] for i, row in enumerate(m)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(a[r][i]))
        a[i], a[p] = a[p], a[i]
        for r in range(i + 1, n):
            f = a[r][i] / a[i][i]
            if f:
                for k in range(i, n + 1):
                    a[r][k] -= f * a[i][k]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (a[i][n] - sum(a[i][k] * x[k] for k in range(i + 1, n))) / a[i][i]
    return x


def _ohms(board: dict) -> dict[str, float]:
    """各元件當前電阻（含故障）；D1 正常時由 _volts 按二極管處理。"""
    r = {"F1": SHORT, "S1": SHORT, "W1": SHORT, "R1": board["R1"], "R2": board["R2"], "R3": board["R3"], "D1": None}
    part, fault = board["part"], board["fault"]
    if part:
        r[part] = OPEN if fault == "open" else SHORT if fault == "short" else board[part] * 12
    return r


def _volts(board: dict, power: bool, extra: tuple[int, int, float] | None = None,
           inject: tuple[int, int, float] | None = None) -> list[float]:
    """節點電壓（7 個，GND=0）。extra＝並在兩點間的電阻（電壓表內阻）；inject＝兩點間注入電流（歐姆檔）。"""
    r = _ohms(board)
    for diode_on in ((True, False) if r["D1"] is None and power else (False,)):
        n = 6
        g = [[1e-12 if i == j else 0.0 for j in range(n)] for i in range(n)]
        b = [0.0] * n

        def stamp(p, q, ohm):
            for x, y in ((p, q), (q, p)):
                if x:
                    g[x - 1][x - 1] += 1 / ohm
                    if y:
                        g[x - 1][y - 1] -= 1 / ohm

        for name, (p, q) in PARTS.items():
            if name == "D1" and r["D1"] is None:
                stamp(p, q, RD if diode_on else OPEN)
                if diode_on:  # 正向導通：VF 串 RD 的諾頓等效
                    b[p - 1] += VF / RD
                    b[q - 1] -= VF / RD
            else:
                stamp(p, q, r[name])
        if power:  # 電池：內阻 0.5Ω
            stamp(1, 0, 0.5)
            b[0] += board["vcc"] / 0.5
        if extra:
            stamp(*extra)
        if inject:
            p, q, i = inject
            if p:
                b[p - 1] += i
            if q:
                b[q - 1] -= i
        v = [0.0] + _solve(g, b)
        if not diode_on or v[4] - v[5] >= VF:
            return v
    return v


def measure(board: dict, mode: str, power: bool, a: int, b: int) -> dict:
    """一次測量：mode V＝直流電壓、R＝電阻；帶電測電阻記為危險操作，不給讀數。"""
    if mode == "R":
        if power:
            return {"text": "----", "unsafe": True, "note": "带电测电阻会损坏万用表，也会读错。先断电。"}
        if a == b:
            return {"text": "0.0 Ω"}
        v = _volts(board, False, inject=(a, b, 1e-6))
        ohm = abs(v[a] - v[b]) / 1e-6
        if ohm > 2e7:
            return {"text": "OL"}
        return {"text": f"{ohm / 1000:.2f} kΩ" if ohm >= 1000 else f"{ohm:.1f} Ω"}
    if a == b:
        return {"text": "0.00 V"}
    v = _volts(board, power, extra=(a, b, METER))
    x = round(v[a] - v[b], 2)
    return {"text": f"{x if x else 0.0:.2f} V"}


def _led(board: dict) -> str:
    v = _volts(board, True)
    if board["part"] == "D1" and board["fault"] != "drift":
        return "off"
    ma = (v[3] - v[4]) / _ohms(board)["R1"] * 1000
    return "off" if ma < 0.05 else "dim" if ma < 3 else "on"


def _make_board(rng: random.Random, fault: tuple[str, str] | None) -> dict:
    b = {"vcc": rng.choice([9.0, 12.0]), "R1": rng.choice([470.0, 680.0, 1000.0]), "R2": rng.choice([10000.0, 15000.0]),
         "R3": rng.choice([4700.0, 10000.0]), "part": None, "fault": None}
    if fault:
        b["part"], b["fault"] = fault
    return b


def _symptom(b: dict) -> str:
    """故障現象：指示燈狀態＋輸出點 TP6 是否正常（由電路算出）。"""
    good = {**b, "part": None, "fault": None}
    led = {"off": "指示灯 D1 不亮", "dim": "指示灯 D1 很暗", "on": "指示灯 D1 正常亮"}[_led(b)]
    ok = abs(_volts(b, True)[6] - _volts(good, True)[6]) < 0.3
    return f"{led}，输出点 TP6 的电压{'正常' if ok else '不对'}。"


def _bench(rng: random.Random, n: int, level: int = 2) -> tuple[dict, dict]:
    pool = [f for f in FAULTS if f[1] == "open"] if level == 1 else FAULTS
    boards = [_make_board(rng, f) for f in rng.sample(pool, n)]
    fmt = lambda r: f"{r / 1000:g}k" if r >= 1000 else f"{r:g}"  # noqa: E731
    pub = {"boards": [{"vcc": b["vcc"], "labels": {"R1": fmt(b["R1"]), "R2": fmt(b["R2"]), "R3": fmt(b["R3"])},
                       "symptom": _symptom(b), "led": _led(b)} for b in boards],
           "points": ["GND", "TP1", "TP2", "TP3", "TP4", "TP5", "TP6"],
           "parts": [{"code": k, "name": v} for k, v in PART_NAME.items()],
           "faults": [{"code": k, "name": v} for k, v in FAULT_NAME.items() if level > 1 or k == "open"], "acts_max": ACTS_MAX}
    if level == 3:
        pub["acts_limit"] = ACTS_LIMIT
    return pub, {"boards": boards}


def _grade_bench(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    checks, ok_all, score = [], True, 0.0
    got = ans.get("boards") if isinstance(ans.get("boards"), list) else []
    limit = pub.get("acts_limit")
    cap = limit or 12
    for i, b in enumerate(truth["boards"]):
        g = got[i] if i < len(got) and isinstance(got[i], dict) else {}
        mine = [a for a in acts if a.get("board") == i]
        part_ok, fault_ok = g.get("part") == b["part"], g.get("fault") == b["fault"]
        unsafe = sum(bool(a.get("unsafe")) for a in mine)
        hit = part_ok and fault_ok
        tidy = 1 <= len(mine) <= cap and not unsafe
        ok_all &= hit and (tidy or not limit)
        s = 50 * part_ok + 30 * hit + (10 if 1 <= len(mine) <= cap else 0) + (10 if mine and not unsafe else 0)
        score += s / len(truth["boards"])
        checks.append({"name": f"第 {i + 1} 块板：找出故障", "ok": hit,
                       "msg": f"故障是{PART_NAME[b['part']]}：{FAULT_NAME[b['fault']]}。{_why(b)}"})
        checks.append({"name": f"第 {i + 1} 块板：测量方法", "ok": tidy, "soft": not limit,
                       "msg": f"测量 {len(mine)} 次" + (f"，其中带电测电阻 {unsafe} 次（危险操作）" if unsafe else "") + (f"；这一关要求 {cap} 次以内且不带电测电阻。" if limit else "；12 次以内且不带电测电阻得满分。")})
    return {"passed": ok_all, "score": round(score), "checks": checks}


def _why(b: dict) -> str:
    """講解：故障元件兩端在通電時的電壓（由電路算出）。"""
    p, q = PARTS[b["part"]]
    name = lambda n: f"TP{n}" if n else "GND"  # noqa: E731
    v = measure(b, "V", True, p, q)["text"]
    return f"通电时 {name(p)} 与 {name(q)} 之间量到 {v}，断电后这两点的电阻是 {measure(b, 'R', False, p, q)['text']}。"


# ================ poster：海報版面 ================

W, H, MARGIN = 100.0, 140.0, 6.0
PALETTES = [("#12324A", ["#FFFFFF", "#FFD166", "#2B5570", "#8A3B12", "#C2410C", "#0B2233"]),
            ("#F7EFE2", ["#2B2118", "#9A3412", "#E8D8BE", "#D9A05B", "#166534", "#FFFFFF"]),
            ("#5B1A2E", ["#FFFFFF", "#FFE3B3", "#7A2E45", "#A3123A", "#1D4ED8", "#3A0E1C"]),
            ("#E6F1EC", ["#10352A", "#B4232A", "#BCD8CB", "#8FBFA9", "#0F766E", "#FFFFFF"])]
COPY = [("prod_mug", "慢煮时光", "一杯暖手的陶瓷杯", "89", "马上选杯"), ("prod_lamp", "点亮书桌", "护眼暖光小台灯", "159", "立即抢购"),
        ("prod_shoe", "轻快出发", "透气缓震跑步鞋", "299", "限时下单")]
BOXES = {"right": (52.0, 50.0, 42.0, 42.0), "bottom": (27.0, 84.0, 46.0, 46.0), "top": (27.0, 8.0, 46.0, 46.0)}
ELS = ("title", "sub", "price", "cta")
EL_NAME = {"title": "标题", "sub": "副标题", "price": "价格", "cta": "按钮"}
SPEC = ["四周留出 6% 的安全边距，文字不出界", "文字之间、文字和产品图都不重叠", "标题、副标题、价格与背景的对比度不低于 4.5:1",
        "按钮上的白字看得清（对比度不低于 4.5:1）", "四个元素左对齐或居中对齐", "从上到下：标题、副标题、价格、按钮；标题最大且至少是副标题的 1.6 倍，价格至少是副标题的 1.2 倍",
        "标题和副标题靠近成一组，与价格明显分开", "副标题字号不小于 4"]
# 高手關：第 3、5 條收緊，另加用色限制，且全部做到才過關
SPEC_HARD = [*SPEC[:2], "标题、副标题、价格与背景的对比度不低于 7:1", SPEC[3], "四个元素左对齐或居中对齐，误差不超过 0.5", *SPEC[5:],
             "文字颜色和按钮底色合计不超过 2 种"]


def _lum(c: str) -> float:
    ch = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    ch = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in ch]
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def contrast(a: str, b: str) -> float:
    """WCAG 對比度。"""
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def el_box(key: str, text: str, e: dict) -> tuple[float, float, float, float]:
    """元素外框（x, y, w, h）：中文 1 字寬、其他 0.6 字寬、行高 1.25；按鈕左右各加 0.8 字、上下各 0.4 字內邊距。前端用同一公式。"""
    s = e["size"]
    w = sum(1.0 if ord(ch) > 255 else 0.6 for ch in text) * s
    h = s * 1.25
    return (e["x"], e["y"], w + 1.6 * s, h + 0.8 * s) if key == "cta" else (e["x"], e["y"], w, h)


def _poster(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    bg, colors = rng.choice(PALETTES)
    prod, t, s, p, c = rng.choice(COPY)
    place = rng.choice(sorted(BOXES))
    text = {"title": t, "sub": s, "price": f"¥{p}", "cta": c}
    low = next(x for x in colors if contrast(x, bg) < 2)
    bx = BOXES[place]
    init = {  # 起始版面：壓圖、出界、對比度不足、層級顛倒
        "title": {"x": round(bx[0] - 8 + rng.uniform(0, 6), 1), "y": round(bx[1] + 10, 1), "size": 6.0, "color": low},
        "sub": {"x": 2.0, "y": round(rng.uniform(30, 44), 1), "size": 6.0, "color": colors[0] if contrast(colors[0], bg) >= 4.5 else colors[1]},
        "price": {"x": 70.0, "y": round(rng.uniform(1, 4), 1), "size": 5.0, "color": low},
        "cta": {"x": round(rng.uniform(30, 40), 1), "y": 128.0, "size": 5.0,
                "color": next((x for x in colors if 1.0 < contrast(x, "#FFFFFF") < 3), low)}}
    pub = {"w": W, "h": H, "bg": bg, "colors": colors, "product": {"img": prod, "box": list(bx)}, "text": text,
           "names": EL_NAME, "init": init, "spec": SPEC, "size_min": 3, "size_max": 16}
    if level == 1:  # 入門：字號、顏色已達標，只剩位置要擺
        good = next(x for x in colors if contrast(x, bg) >= 4.5)
        btn = next(x for x in colors if contrast(x, "#FFFFFF") >= 4.5)
        for k, size in (("title", 10.0), ("sub", 5.0), ("price", 8.0), ("cta", 5.0)):
            init[k].update(size=size, color=btn if k == "cta" else good)
    elif level == 3:
        pub.update(spec=SPEC_HARD, strict=True)
    return pub, {}


def _clean_els(ans: dict, pub: dict) -> dict | None:
    out = {}
    els = ans.get("els") if isinstance(ans, dict) else None
    for k in ELS:
        e = els.get(k) if isinstance(els, dict) else None
        if not isinstance(e, dict) or e.get("color") not in pub["colors"]:
            return None
        try:
            x, y, s = float(e["x"]), float(e["y"]), float(e["size"])
        except (KeyError, TypeError, ValueError):
            return None
        if not (-50 <= x <= 150 and -50 <= y <= 200 and pub["size_min"] <= s <= pub["size_max"]):
            return None
        out[k] = {"x": x, "y": y, "size": s, "color": e["color"]}
    return out


def _overlap(a, b) -> bool:
    return a[0] < b[0] + b[2] - 0.2 and b[0] < a[0] + a[2] - 0.2 and a[1] < b[1] + b[3] - 0.2 and b[1] < a[1] + a[3] - 0.2


def _grade_poster(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    els = _clean_els(ans, pub)
    if els is None:
        raise att.TestError(400, "作答格式不对")
    bx = {k: el_box(k, pub["text"][k], els[k]) for k in ELS}
    eps = 0.05
    out_of = [EL_NAME[k] for k, (x, y, w, h) in bx.items()
              if x < MARGIN - eps or y < MARGIN - eps or x + w > W - MARGIN + eps or y + h > H - MARGIN + eps]
    allb = [(EL_NAME[k], bx[k]) for k in ELS] + [("产品图", tuple(pub["product"]["box"]))]
    ov = [f"{n1}和{n2}" for i, (n1, b1) in enumerate(allb) for n2, b2 in allb[i + 1:] if _overlap(b1, b2)]
    cr = {k: contrast(els[k]["color"], pub["bg"]) for k in ("title", "sub", "price")}
    strict = bool(pub.get("strict"))  # 高手關
    cr_min, tol = (7.0, 0.5) if strict else (4.5, 1.5)
    low = [f"{EL_NAME[k]} {v:.1f}:1" for k, v in cr.items() if v < cr_min]
    btn = contrast(els["cta"]["color"], "#FFFFFF")
    lefts = [bx[k][0] for k in ELS]
    mids = [bx[k][0] + bx[k][2] / 2 for k in ELS]
    sz = {k: els[k]["size"] for k in ELS}
    bot = lambda k: bx[k][1] + bx[k][3]  # noqa: E731
    g1, g2 = bx["sub"][1] - bot("title"), bx["price"][1] - bot("sub")
    ordered = bx["title"][1] < bx["sub"][1] < bx["price"][1] < bx["cta"][1]
    checks = [
        {"name": "安全边距", "ok": not out_of, "hard": True, "msg": "出界：" + "、".join(out_of) if out_of else "四周留白足够"},
        {"name": "互不重叠", "ok": not ov, "hard": True, "msg": "重叠：" + "、".join(ov) if ov else "没有重叠"},
        {"name": "文字对比度", "ok": not low, "hard": True, "msg": "不足：" + "、".join(low) if low else "文字都看得清"},
        {"name": "按钮对比度", "ok": btn >= 4.5, "msg": f"白字对按钮底色 {btn:.1f}:1"},
        {"name": "对齐", "ok": min(max(lefts) - min(lefts), max(mids) - min(mids)) <= tol + (1e-6 if strict else 0),
         "msg": f"左边缘最多差 {max(lefts) - min(lefts):.1f}，中线最多差 {max(mids) - min(mids):.1f}（{tol:g} 以内算对齐）"},
        {"name": "信息层级", "ok": ordered and sz["title"] == max(sz.values()) and sz["title"] >= 1.6 * sz["sub"] - 1e-6
         and sz["price"] >= 1.2 * sz["sub"] - 1e-6,
         "msg": f"标题是副标题的 {sz['title'] / sz['sub']:.1f} 倍，价格是 {sz['price'] / sz['sub']:.1f} 倍" + ("" if ordered else "；上下顺序不对")},
        {"name": "分组", "ok": 0 <= g1 <= 6 and g2 >= max(4.0, 1.5 * g1), "msg": f"标题到副标题间距 {g1:.1f}，副标题到价格间距 {g2:.1f}"},
        {"name": "小字可读", "ok": sz["sub"] >= 4, "msg": f"副标题字号 {sz['sub']:g}"}]
    if strict:
        used = len({els[k]["color"] for k in ELS})
        checks.append({"name": "用色克制", "ok": used <= 2, "msg": f"用了 {used} 种颜色"})
    n = sum(c["ok"] for c in checks)
    passed = n >= (len(checks) if strict else 7) and all(c["ok"] for c in checks if c.get("hard"))
    return {"passed": passed, "score": round(100 * n / len(checks)), "checks": checks}


# ================ timeline：口播粗剪 ================

# 每條：(文字, 秒, 是否保留, 需配的畫面或 None)；保留片段按正確順序排列，不保留的附原因；
# own＝一看就屬於本主題的保留片段序號（高手關混進別的主題當干擾，不用含糊的句子）
SCRIPTS = [
    {"title": "30 秒教你挑西瓜", "own": (0, 1, 4), "max": 27, "keep": [
        ("买西瓜总是踩雷？三步就能挑到甜的。", 4.0, None), ("第一步，看瓜蒂，卷曲发绿的更新鲜。", 4.5, "西瓜蒂特写"),
        ("第二步，看纹路，条纹清楚、底色发黄更熟。", 5.0, "西瓜花纹特写"), ("第三步，轻轻拍一拍，声音清脆就可以。", 4.5, "手拍西瓜"),
        ("学会了就点个收藏，下次买瓜用得上。", 4.0, None)],
     "bad": [("第二步，看纹……不对，重来一下。", 3.0, "口误，后面有说完整的一条"), ("呃……那个……（停顿）", 2.5, "无内容的停顿"),
             ("第一步，看瓜蒂，绿的新鲜，呃，差不多这样。", 4.5, "重复片段，表达不如另一条清楚")], "extra": ["超市收银台"]},
    {"title": "租房验房别漏这三处", "own": (0, 1, 4), "max": 28, "keep": [
        ("签合同之前，这三个地方一定要先看。", 4.0, None), ("先开水龙头，看水压，也看下水快不快。", 4.5, "打开水龙头"),
        ("再试每个插座，带一个充电器就够了。", 4.5, "充电器插进插座"), ("最后看墙角和窗边，有水渍说明漏过水。", 5.0, "墙角水渍"),
        ("三处都没问题，再谈价格和签字。", 4.0, None)],
     "bad": [("再试每个插、插座……等一下我重说。", 3.0, "口误，后面有说完整的一条"), ("刚才那条录上了吗？", 2.0, "和工作人员的对话，不是内容"),
             ("最后看墙角，有水，就是漏水那种水。", 4.0, "重复片段，表达不如另一条清楚")], "extra": ["搬家货车"]},
    {"title": "手冲咖啡新手入门", "own": (0, 1, 2), "max": 29, "keep": [
        ("第一次做手冲，记住这个顺序就不会乱。", 4.0, None), ("先用热水冲一遍滤纸，去掉纸味。", 4.5, "热水冲滤纸"),
        ("倒入咖啡粉后，先注一点水，闷蒸三十秒。", 5.0, "咖啡粉鼓起气泡"), ("闷蒸之后再分两次注水，从中心往外画圈。", 5.0, "细水流画圈注水"),
        ("滤完就可以喝了，觉得苦就把粉磨粗一点。", 4.5, None)],
     "bad": [("先用热水冲一遍，冲一遍，呃，什么来着。", 3.5, "口误，另有说完整的一条"), ("（咳嗽）不好意思。", 2.0, "无内容的片段"),
             ("闷蒸之后再注水，画圈，大概就是画圈。", 4.0, "重复片段，表达不如另一条清楚")], "extra": ["咖啡店招牌"]},
]


def media_id(text: str) -> str:
    """口播粗剪的聲音和影片文件名（static/sim/timeline/，見 tools/exam_art/timeline_build.py）：文字的指紋，看不出哪條是廢片。"""
    return hashlib.md5(text.encode()).hexdigest()[:12]


def _timeline(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    s = rng.choice(SCRIPTS)
    if level == 1:    # 入門：1 條廢片，不配畫面
        s = {**s, "keep": [(t, d, None) for t, d, _ in s["keep"]], "bad": [rng.choice(s["bad"])], "extra": []}
    elif level == 3:  # 高手：另外兩個主題各混進 1 條片段和 1 個畫面，時長只留 1 秒餘量
        other = [x for x in SCRIPTS if x is not s]
        mixed = [x["keep"][rng.choice(x["own"])] for x in other]
        s = {**s, "max": math.ceil(sum(d for _, d, _ in s["keep"])) + 1,
             "bad": s["bad"] + [(t, d, "别的视频的素材，和本条无关") for t, d, _ in mixed],
             "extra": s["extra"] + [rng.choice([b for _, _, b in x["keep"] if b]) for x in other]}
    ids = [f"s{n}" for n in rng.sample(range(10, 99), len(s["keep"]) + len(s["bad"]))]
    segs, order, broll, why = [], [], {}, {}
    shots = [b for _, _, b in s["keep"] if b] + s["extra"]
    rng.shuffle(shots)
    bid = {name: f"b{i + 1}" for i, name in enumerate(shots)}
    for sid, (t, d, b) in zip(ids, s["keep"]):
        segs.append({"id": sid, "text": t, "dur": d})
        order.append(sid)
        if b:
            broll[sid] = bid[b]
    for sid, (t, d, w) in zip(ids[len(s["keep"]):], s["bad"]):
        segs.append({"id": sid, "text": t, "dur": d})
        why[sid] = w
    while [x["id"] for x in segs if x["id"] in order] == order:
        rng.shuffle(segs)
    for x in segs:  # 2026-12-20：真的有聲音和影片（原來只有字幕和表情圖標）
        x["a"] = media_id(x["text"])
    pub = {"title": s["title"], "max_sec": s["max"], "segs": segs, "host": media_id(s["title"]),
           "brolls": [{"id": v, "name": k, "v": media_id(k)} for k, v in bid.items()],
           "n_broll": len(broll), "spec": ["删掉口误、停顿、重复和无关的片段", "把剩下的片段排成通顺的顺序",
                                          f"成片不超过 {s['max']} 秒", f"给 {len(broll)} 句讲具体动作的话配上对应画面（有 1 个画面用不上）"]}
    if level == 1:
        pub["spec"] = ["删掉 1 条废片", *pub["spec"][1:3]]
    elif level == 3:
        pub["spec"][0] = "删掉口误、停顿、重复和别的视频的片段"
        pub["spec"][3] = f"给 {len(broll)} 句讲具体动作的话配上对应画面（有 {len(s['extra'])} 个画面用不上），全部配对"
        pub["strict"] = True
    return pub, {"order": order, "broll": broll, "why": why}


def _grade_timeline(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    seg = {x["id"]: x for x in pub["segs"]}
    order, br = ans.get("order"), ans.get("broll") or {}
    if not isinstance(order, list) or len(set(map(str, order))) != len(order) or any(x not in seg for x in order) or not isinstance(br, dict):
        raise att.TestError(400, "作答格式不对")
    left = [x for x in order if x in truth["why"]]
    lost = [x for x in truth["order"] if x not in order]
    kept = [x for x in order if x in truth["order"]]
    seq = not lost and kept == truth["order"]
    sec = sum(seg[x]["dur"] for x in order)
    hit = sum(br.get(k) == v for k, v in truth["broll"].items())
    wrong = sum(1 for k, v in br.items() if v and truth["broll"].get(k) != v)
    nb = len(truth["broll"])
    q = lambda i: f"「{seg[i]['text']}」"  # noqa: E731
    checks = [
        {"name": "废片删干净", "ok": not left, "hard": True, "msg": "；".join(f"{q(i)}应删：{truth['why'][i]}" for i in left) or "口误、停顿和重复都删掉了"},
        {"name": "没有误删", "ok": not lost, "hard": True, "msg": "误删：" + "、".join(q(i) for i in lost) if lost else "有用的内容都保留了"},
        {"name": "顺序通顺", "ok": seq, "hard": True, "msg": "顺序正确" if seq else "正确顺序：" + " → ".join(q(i) for i in truth["order"])},
        {"name": "时长达标", "ok": 0 < sec <= pub["max_sec"], "msg": f"成片 {sec:g} 秒，上限 {pub['max_sec']} 秒"},
        {"name": "画面对位", "ok": hit >= nb - 1 and not wrong or hit == nb, "msg": f"配对 {hit} / {nb}" + (f"，配错 {wrong} 处" if wrong else "")}]
    if not nb:  # 入門關不配畫面
        checks.pop()
    strict = bool(pub.get("strict"))
    if strict:
        checks[-1]["ok"] = hit == nb and not wrong
    n = sum(c["ok"] for c in checks)
    return {"passed": n >= len(checks) - (not strict) and all(c["ok"] for c in checks if c.get("hard")), "score": round(100 * n / len(checks)), "checks": checks}


# ================ 通用 ================

def build(sim: str, tag: str, practice: bool = False, level: int = 2) -> tuple[dict, dict]:
    """按 tag 派生一道題：返回（可下發內容, 答案）。level＝關卡；練習的 bench 前兩關只給 1 塊板。"""
    rng = random.Random(_seed(f"{sim}:{tag}"))
    if sim == "bench":
        return _bench(rng, 1 if practice and level < TOP else N_BOARDS, level)
    return {"poster": _poster, "timeline": _timeline, "light": sim_light.build, "pcb": sim_pcb.build, "fw": sim_fw.build, "cad": sim_cad.build, "qc": sim_qc.build, "shot": sim_shot.build, "matte": sim_matte.build, "listing": sim_listing.build, "tone": sim_tone.build, "caption": sim_caption.build, "story": sim_story.build, "recap": sim_recap.build, "retouch": sim_retouch.build, "draft": sim_draft.build, "dub": sim_dub.build, "motor": sim_motor.build, "aifw": sim_aifw.build, "edge": sim_edge.build, "gauge": sim_gauge.build, "api": sim_api.build, "agent": sim_agent.build, "swap": sim_swap.build, "dash": sim_dash.build, "ui": sim_ui.build, "aiui": sim_aiui.build, "rack": sim_rack.build, "sql": sim_sql.build}[sim](rng, level)


def _grade_light(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    li = sim_light.clean(ans, pub)
    if li is None:
        raise att.TestError(400, "作答格式不对")
    return sim_light.grade(pub, truth, li)


def _grade_pcb(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_pcb.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_pcb.grade(pub, truth, a)


def _grade_fw(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    c = sim_fw.clean(ans, pub)
    if c is None:
        raise att.TestError(400, "作答格式不对")
    return sim_fw.grade(pub, truth, c)


def _grade_cad(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    c = sim_cad.clean(ans, pub)
    if c is None:
        raise att.TestError(400, "作答格式不对")
    return sim_cad.grade(pub, truth, c)


def _grade_qc(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_qc.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_qc.grade(pub, truth, a)


def _grade_shot(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_shot.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_shot.grade(pub, truth, a)


def _grade_matte(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_matte.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_matte.grade(pub, truth, a)


def _grade_listing(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_listing.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_listing.grade(pub, truth, a)


def _grade_tone(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_tone.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_tone.grade(pub, truth, a)


def _grade_caption(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_caption.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_caption.grade(pub, truth, a)


def _grade_story(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_story.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_story.grade(pub, truth, a)


def _grade_recap(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_recap.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_recap.grade(pub, truth, a)


def _grade_retouch(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_retouch.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_retouch.grade(pub, truth, a)


def _grade_draft(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_draft.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_draft.grade(pub, truth, a)


def _grade_dub(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_dub.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_dub.grade(pub, truth, a)


def _grade_motor(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    c = sim_motor.clean(ans, pub)
    if c is None:
        raise att.TestError(400, "作答格式不对")
    return sim_motor.grade(pub, truth, c)


def _grade_aifw(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_aifw.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_aifw.grade(pub, truth, a)


def _grade_edge(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    c = sim_edge.clean(ans, pub)
    if c is None:
        raise att.TestError(400, "作答格式不对")
    return sim_edge.grade(pub, truth, c)


def _grade_gauge(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    c = sim_gauge.clean(ans, pub)
    if c is None:
        raise att.TestError(400, "作答格式不对")
    return sim_gauge.grade(pub, truth, c, acts)


def _grade_api(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_api.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_api.grade(pub, truth, a)


def _grade_agent(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_agent.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_agent.grade(pub, truth, a)


def _grade_swap(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_swap.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_swap.grade(pub, truth, a)


def _grade_rack(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_rack.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_rack.grade(pub, truth, a)


def _grade_sql(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_sql.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_sql.grade(pub, truth, a)


def _grade_dash(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_dash.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_dash.grade(pub, truth, a)


def _grade_ui(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_ui.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_ui.grade(pub, truth, a)


def _grade_aiui(pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    a = sim_aiui.clean(ans, pub)
    if a is None:
        raise att.TestError(400, "作答格式不对")
    return sim_aiui.grade(pub, truth, a)


def grade(sim: str, pub: dict, truth: dict, ans: dict, acts: list) -> dict:
    """判分（純函數）：返回 {passed, score, checks:[{name, ok, msg}]}。"""
    if not isinstance(ans, dict):
        raise att.TestError(400, "作答格式不对")
    return {"bench": _grade_bench, "poster": _grade_poster, "timeline": _grade_timeline, "light": _grade_light, "pcb": _grade_pcb, "fw": _grade_fw, "cad": _grade_cad, "qc": _grade_qc, "shot": _grade_shot, "matte": _grade_matte, "listing": _grade_listing, "tone": _grade_tone, "caption": _grade_caption, "story": _grade_story, "recap": _grade_recap, "retouch": _grade_retouch, "draft": _grade_draft, "dub": _grade_dub, "motor": _grade_motor, "aifw": _grade_aifw, "edge": _grade_edge, "gauge": _grade_gauge, "api": _grade_api, "agent": _grade_agent, "swap": _grade_swap, "rack": _grade_rack, "dash": _grade_dash, "ui": _grade_ui, "aiui": _grade_aiui, "sql": _grade_sql}[sim](pub, truth, ans, acts)


def _meta(sim: str) -> dict:
    return {"sim": sim, "scene": SIMS[sim]["scene"], "title": SIMS[sim]["title"], "stem": SIMS[sim]["stem"], "formal": SIMS[sim].get("formal", True)}


def _read(board: dict, n: int, body: dict) -> dict:
    """校驗測量請求並讀數。"""
    a, b, mode = body.get("a"), body.get("b"), body.get("mode")
    if mode not in ("V", "R") or not all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 6 for x in (a, b)):
        raise att.TestError(400, "测量参数不对")
    return {"board": n, "mode": mode, "power": bool(body.get("power")), "a": a, "b": b,
            **measure(board, mode, bool(body.get("power")), a, b)}


def _read_part(pub: dict, truth: dict, body: dict) -> dict:
    """gauge：用卡尺和天平複核一個零件。"""
    r = sim_gauge.read(pub, truth, body.get("part"))
    if not r:
        raise att.TestError(400, "测量参数不对")
    return r


TRY = {"api": sim_api.act, "agent": sim_agent.act, "swap": sim_swap.act, "rack": sim_rack.act, "sql": sim_sql.act}      # 可以反覆試跑的訓練；不影響判分


def _try(sim: str, pub: dict, truth: dict, body: dict) -> dict:
    """api：發一次請求、試跑一晚或試規則；agent：用昨晚的任務試跑；swap：在機房做一步；rack：測試一次鏈路；sql：運行一句查詢。"""
    r = TRY[sim](pub, truth, body)
    if r is None:
        raise att.TestError(400, "操作参数不对")
    return r


# ---- 正式題 ----

def _sim_of(conn: Connection, attempt: dict) -> tuple[str, int]:
    """（模擬器, 關卡）；關卡沒寫的舊題為第 2 關。"""
    c = conn.execute(select(Question.content).where(Question.id == attempt["question_id"])).scalar_one() or {}
    return c["sim"], c.get("level", 2)


def formal_stem(sim: str) -> str:
    """正式題的題面（按所用關卡）。"""
    lv = SIMS[sim].get("formal_level", 2)
    return SIMS[sim]["stem"] if lv == 2 else LEVELS[sim][lv][2]


def view_extra(conn: Connection, attempt: dict) -> dict:
    """作答頁附加字段：模擬器內容和已有測量記錄；交卷後附自己的作答。"""
    sim, lv = _sim_of(conn, attempt)
    a = attempt["answers"] or {}
    return {**_meta(sim), **({"stem": LEVELS[sim][lv][2]} if lv != 2 else {}), "data": build(sim, f"a{attempt['id']}", level=lv)[0], "acts": a.get("acts") or [], "final": a.get("final")}


def act(conn: Connection, attempt_id: int, user_id: int, body: dict) -> dict:
    """正式題測量一次（bench 萬用表、gauge 卡尺複核）；記入作答記錄，交卷時用於判分。"""
    a = att.get(conn, attempt_id, user_id)
    att._check_open(conn, a)
    sim, lv = _sim_of(conn, a) if a["qtype"] == QTYPE else ("", 2)
    if sim not in ("bench", "gauge", *TRY):
        raise att.TestError(400, "本题没有测量操作")
    if sim in TRY:    # 試多少次都可以，不影響判分，不必記錄
        return {"act": _try(sim, *build(sim, f"a{attempt_id}", level=lv), body), "left": ACTS_MAX}
    ans = conn.execute(select(TestAttempt.answers).where(TestAttempt.id == attempt_id).with_for_update()).scalar_one() or {}
    acts = list(ans.get("acts") or [])
    if len(acts) >= ACTS_MAX:
        raise att.TestError(409, f"最多测量 {ACTS_MAX} 次")
    if sim == "gauge":
        pub, truth = build("gauge", f"a{attempt_id}", level=lv)
        done = sim_gauge.measured(pub, acts)
        if body.get("part") not in done and len(done) >= sim_gauge.HAND:
            raise att.TestError(409, f"最多复核 {sim_gauge.HAND} 个零件")
        r = _read_part(pub, truth, body)
        if body["part"] not in done:
            conn.execute(update(TestAttempt).where(TestAttempt.id == attempt_id).values(answers={**ans, "acts": acts + [r]}))
            done = [*done, body["part"]]
        return {"act": r, "left": sim_gauge.HAND - len(done)}
    boards, n = build("bench", f"a{attempt_id}", level=lv)[1]["boards"], body.get("board")
    if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n < len(boards):
        raise att.TestError(400, "测量参数不对")
    r = _read(boards[n], n, body)
    conn.execute(update(TestAttempt).where(TestAttempt.id == attempt_id).values(answers={**ans, "acts": acts + [r]}))
    return {"act": r, "left": ACTS_MAX - len(acts) - 1}


def submit(conn: Connection, attempt_id: int, user_id: int, answer: dict | None) -> dict:
    """交卷（只能一次）；answer 為 None＝放棄，記未通過。返回最新記錄。"""
    a = att.get(conn, attempt_id, user_id)
    att._check_open(conn, a)
    if a["qtype"] != QTYPE:
        raise att.TestError(400, "本题不是操作模拟题")
    sim, lv = _sim_of(conn, a)
    pub, truth = build(sim, f"a{attempt_id}", level=lv)
    # 鎖住記錄再讀測量記錄，避免與同時進行的測量互相覆蓋
    old = conn.execute(select(TestAttempt.answers).where(TestAttempt.id == attempt_id).with_for_update()).scalar_one() or {}
    acts = old.get("acts") or []
    res = ({"passed": False, "score": 0, "checks": []} if answer is None else grade(sim, pub, truth, answer, acts))
    res = {**res, "sim": sim, "reason": "放弃作答" if answer is None else ("达到通过要求" if res["passed"] else "未达到通过要求")}
    r = conn.execute(update(TestAttempt).where(TestAttempt.id == attempt_id, TestAttempt.status == "active").values(
        status="submitted", finished_at=att.now(), answers={"acts": acts, "final": answer}, result=res, passed=res["passed"]))
    if not r.rowcount:
        raise att.TestError(409, "本题已交卷")
    if res["passed"]:
        chg = progress.recompute(conn, user_id, a["skill_code"])
        res = {**res, "stage_change": {k: chg[k] for k in ("before", "before_name", "after", "after_name", "upgraded")},
               "rechecked": chg["rechecked"]}
        conn.execute(update(TestAttempt).where(TestAttempt.id == attempt_id).values(result=res))
    else:
        from . import rechecks  # M17-12：複核沒通過 → 待重新驗證（普通作答沒過不影響）

        rechecks.on_fail(conn, a["recheck_id"])
    return att.get(conn, attempt_id, user_id)


# ---- 練習（無狀態） ----

_TOKEN = re.compile(r"^(bench|poster|timeline|light|pcb|fw|cad|qc|shot|matte|listing|tone|caption|story|recap|retouch|draft|dub|motor|aifw|edge|gauge|api|agent|swap|rack|sql|dash|ui|aiui)(?:\.([1-3]))?\.[0-9a-f]{16}$")


def token_level(token: str) -> int:
    """token 的關卡；不帶關卡的（今日挑戰、舊局）為第 2 關。"""
    m = _TOKEN.match(token or "")
    return int(m[2]) if m and m[2] else 2


def practice_new(sim: str, token: str = "", level: int = 2) -> dict:
    """開一局練習：token＋題目內容；今日挑戰由 arena.py 給定 token。"""
    if sim not in SIMS or level not in LEVELS[sim]:
        raise att.TestError(404, "没有这个训练")
    token = token or f"{sim}.{level}.{secrets.token_hex(8)}"
    lv = token_level(token)
    return {"token": token, "skill_code": SIMS[sim]["skill"], **_meta(sim), "level": lv, "level_name": LEVELS[sim][lv][0],
            "stem": LEVELS[sim][lv][2], "data": _practice(token)[1]}


def _practice(token: str) -> tuple[str, dict, dict]:
    if not _TOKEN.match(token or ""):
        raise att.TestError(404, "训练已失效，请重新开始")
    sim = token.split(".")[0]
    return (sim, *build(sim, "p:" + token, True, token_level(token)))


def practice_act(token: str, body: dict) -> dict:
    """練習測量一次（不記錄）。"""
    sim, pub, truth = _practice(token)
    if sim == "gauge":
        return {"act": _read_part(pub, truth, body), "left": sim_gauge.HAND}
    if sim in TRY:
        return {"act": _try(sim, pub, truth, body), "left": ACTS_MAX}
    if sim != "bench":
        raise att.TestError(400, "本题没有测量操作")
    n = body.get("board") or 0
    if not 0 <= n < len(truth["boards"]):
        raise att.TestError(400, "测量参数不对")
    return {"act": _read(truth["boards"][n], n, body), "left": ACTS_MAX}


def practice_check(token: str, answer: dict, acts: list) -> dict:
    """練習判分：測量記錄由前端帶回（只影響練習的方法分，不計驗證）。"""
    sim, pub, truth = _practice(token)
    return {"sim": sim, "level": token_level(token), **grade(sim, pub, truth, answer, [x for x in acts if isinstance(x, dict)][:ACTS_MAX])}


def practice_list() -> list[dict]:
    """訓練場列表（含各關名稱和說明）。"""
    return [{**_meta(k), "skill_code": v["skill"], "levels": [{"n": n, "name": x[0], "desc": x[1]} for n, x in LEVELS[k].items()]} for k, v in SIMS.items()]


# ---- 建題 ----

def seed(conn: Connection, per_skill: int = 3) -> dict[str, list[int]]:
    """冪等建模板和題目並直接上架；每技能 3 道（參數按作答派生，內容每次不同）。帶 baseline 的（純 AI 能過）把已入庫的題轉為練習題。"""
    from .qbank import audit

    out = {}
    for sim, m in SIMS.items():
        code = f"{m['skill']}-sim-{sim}-v1"
        if not m.get("formal", True):
            if "baseline" in m:
                for qid in conn.execute(update(Question).where(Question.template_code == code, Question.practice_only.is_(False))
                                        .values(practice_only=True, ai_baseline=m["baseline"]).returning(Question.id)).scalars().all():
                    audit(conn, "auto-prelaunch", "sim.demote", f"q{qid}", {"sim": sim, "baseline": m["baseline"]})
            continue
        conn.execute(pg_insert(QuestionTemplate).values(
            code=code, skill_code=m["skill"], kind="micro", qtype=QTYPE, title=m["title"], time_limit_sec=m["sec"],
            variables={}, gen_instructions="（操作模擬題由 sim_tasks 程序出題和判分）", needs_media=False,
            active=True).on_conflict_do_nothing(index_elements=["code"]))
        lv = m.get("formal_level", 2)
        content = {"sim": sim, "stem": formal_stem(sim), **({"level": lv} if lv != 2 else {})}
        conn.execute(update(QuestionTemplate).where(QuestionTemplate.code == code).values(time_limit_sec=m["sec"]))
        # 改關卡會連帶改變已交卷作答的題面（都是重算的）；有人交過卷的題改不得，要另加新題
        for qid in conn.execute(update(Question).where(Question.template_code == code, func.coalesce(Question.content["level"].as_integer(), 2) != lv, ~exists().where(
                TestAttempt.question_id == Question.id, TestAttempt.status == "submitted")).values(content=content).returning(Question.id)).scalars().all():
            audit(conn, "auto-prelaunch", "sim.level", f"q{qid}", {"sim": sim, "level": lv})
        ids = []
        for i in range(1, per_skill + 1):
            key = f"{sim}-{i}"
            qid = conn.execute(select(Question.id).where(Question.template_code == code, Question.combo_key == key)).scalar()
            if qid is None:
                qid = conn.execute(Question.__table__.insert().values(
                    template_code=code, skill_code=m["skill"], kind="micro", qtype=QTYPE, variables={"sim": sim}, combo_key=key,
                    content=content, status="approved", media_status="none", source="sim",
                    gen_model="").returning(Question.id)).scalar_one()
                audit(conn, "auto-prelaunch", "sim.seed", f"q{qid}", {"sim": sim, "skill": m["skill"]})
            ids.append(qid)
        out[m["skill"]] = ids
    return out


if __name__ == "__main__":
    from .db import get_engine

    with get_engine().begin() as c:
        print(seed(c))
