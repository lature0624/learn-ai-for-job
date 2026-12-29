<!-- M16 實操訓練場（2026-12-13）：不登錄可玩、不限次數、每局參數不同、提交後立即逐項講評，不計驗證。
     M16-5：今日挑戰（全站同一局，北京時間換題）；登錄後連勝和最好成績存服務端並計入努力線，未登錄只存本地。
     M16-5b：每個訓練 3 關（入門、進階、高手），過一關解鎖下一關；今日挑戰固定為進階難度。
     數據：/api/arena、/api/arena/{sim}/new、/api/arena/{token}/act、/api/arena/{token}/check。 -->
<template>
  <view class="page" :style="sceneStyle(g ? g.scene : 'studio')">
    <text v-if="err" class="err">{{ err }}</text>
    <template v-if="!g">
      <text class="h1">实操训练场</text>
      <view v-if="daily" class="daily" @click="play('daily')">
        <view class="dt"><text class="it">☀️ {{ daily.ai ? '本周 AI 工具挑战' : '今日挑战' }}</text><text class="dx">{{ daily.mine && daily.mine.passed ? '✓ 已过关' : '+10 XP' }}</text></view>
        <text class="p dk">{{ ICON[daily.sim] }} {{ daily.title }}</text>
        <text class="dn">{{ dailyText(daily) }}</text>
      </view>
      <view v-for="x in list" :key="x.sim" class="item" :style="sceneStyle(x.scene)" @click="play(x.sim, curLv(x.sim))">
        <text class="it">{{ ICON[x.sim] }} {{ x.title }}</text>
        <text class="p">{{ DESC[x.sim] }}</text>
        <text class="rec">{{ recText(x.sim) }}</text>
        <view class="lvs">
          <view v-for="l in levelView(x.levels, all[x.sim])" :key="l.n" :class="['lv', { done: l.done, cur: l.cur && !l.done, lock: !l.open }]" @click.stop="pick(x.sim, l)">
            <text>{{ l.done ? '✓' : l.open ? '▶' : '🔒' }} {{ l.name }}</text>
          </view>
        </view>
      </view>
      <text v-if="!logged" class="lk" @click="goLogin">登录保存成绩 ›</text>
    </template>

    <template v-else>
      <view class="top"><text class="h1">{{ isDaily ? '☀️ 今日挑战 · ' : ICON[g.sim] + ' ' }}{{ g.title }}{{ isDaily ? '' : ` · ${g.level_name}` }}</text><text class="lk" @click="leave">换一个</text></view>
      <template v-if="res">
        <view class="hero"><ScoreHero :tone="res.passed ? 'pass' : 'fail'" :score="res.score" :title="res.passed ? '过关！' : res.score >= 60 ? '差一点' : '还没过关'" :sub="streakText" /></view>
        <SimChecks :checks="res.checks" />
        <QcReveal v-if="res.reveal" :images="res.reveal" />
        <ShotReveal v-if="res.shots" :shots="res.shots" />
        <MatteReveal v-if="res.matte" :m="res.matte" />
        <ListingReveal v-if="res.listing" :m="res.listing" />
        <ToneReveal v-if="res.tone" :m="res.tone" />
        <CaptionReveal v-if="res.caption" :m="res.caption" />
        <StoryReveal v-if="res.story" :m="res.story" />
        <RecapReveal v-if="res.recap" :m="res.recap" />
        <RetouchReveal v-if="res.retouch" :m="res.retouch" />
        <DraftReveal v-if="res.draft" :m="res.draft" />
        <DubReveal v-if="res.dub" :m="res.dub" />
        <MotorReveal v-if="res.motor" :m="res.motor" />
        <AifwReveal v-if="res.aifw" :m="res.aifw" />
        <EdgeReveal v-if="res.edge" :m="res.edge" />
        <GaugeReveal v-if="res.gauge" :m="res.gauge" />
        <ApiReveal v-if="res.api" :m="res.api" />
        <AgentReveal v-if="res.agent" :m="res.agent" />
        <SwapReveal v-if="res.swap" :m="res.swap" />
        <RackReveal v-if="res.rack" :m="res.rack" />
        <SqlReveal v-if="res.sql" :m="res.sql" />
        <DashReveal v-if="res.dash" :m="res.dash" />
        <AiuiReveal v-if="res.aiui" :m="res.aiui" />
        <UiReveal v-if="res.ui" :m="res.ui" />
        <view v-if="isDaily && !res.passed" class="cta" @click="play('daily')">重新挑战</view>
        <view v-if="next" class="cta next" @click="play(g.sim, next.n)"><text>下一关：{{ next.name }} ›</text><text class="nd">{{ next.desc }}</text></view>
        <view :class="['cta', { ghost: next || (isDaily && !res.passed) }]" @click="play(g.sim, isDaily ? curLv(g.sim) : g.level)">{{ isDaily ? '练一局新的' : '再来一局' }}</view>
        <view class="cta ghost" @click="goSkill">{{ res.passed && g.formal ? '去参加正式测试' : '看这项技能的学习资料' }}</view>
      </template>
      <template v-else>
        <text class="p">{{ g.stem }}</text>
        <SimPlayer :key="g.token" :sim="g.sim" :data="g.data" :ans="ans" :acts="acts" :measure="measure" />
        <view :class="['cta', { off: busy }]" @click="check">完成，看结果</view>
      </template>
    </template>
  </view>
</template>

<script setup>
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import ListingReveal from '../../components/ListingReveal.vue'
import ToneReveal from '../../components/ToneReveal.vue'
import CaptionReveal from '../../components/CaptionReveal.vue'
import StoryReveal from '../../components/StoryReveal.vue'
import RecapReveal from '../../components/RecapReveal.vue'
import RetouchReveal from '../../components/RetouchReveal.vue'
import DraftReveal from '../../components/DraftReveal.vue'
import DubReveal from '../../components/DubReveal.vue'
import MotorReveal from '../../components/MotorReveal.vue'
import AifwReveal from '../../components/AifwReveal.vue'
import EdgeReveal from '../../components/EdgeReveal.vue'
import ApiReveal from '../../components/ApiReveal.vue'
import AgentReveal from '../../components/AgentReveal.vue'
import SwapReveal from '../../components/SwapReveal.vue'
import RackReveal from '../../components/RackReveal.vue'
import SqlReveal from '../../components/SqlReveal.vue'
import DashReveal from '../../components/DashReveal.vue'
import AiuiReveal from '../../components/AiuiReveal.vue'
import UiReveal from '../../components/UiReveal.vue'
import GaugeReveal from '../../components/GaugeReveal.vue'
import MatteReveal from '../../components/MatteReveal.vue'
import QcReveal from '../../components/QcReveal.vue'
import ScoreHero from '../../components/ScoreHero.vue'
import ShotReveal from '../../components/ShotReveal.vue'
import SimChecks from '../../components/SimChecks.vue'
import SimPlayer from '../../components/SimPlayer.vue'
import { call, session, store } from '../../utils/session.js'
import { clearedLv, dailyText, emptyAnswer, levelView, loadArena, recordArena, sceneStyle } from '../../utils/sim.js'
import { loadSfx, playFx } from '../../utils/sfx.js'

const ICON = { bench: '🔌', poster: '🎨', timeline: '🎬', light: '💡', pcb: '🟩', fw: '🕹️', cad: '📦', qc: '🔍', shot: '🎞️', matte: '✂️', listing: '🛍️', tone: '🌗', caption: '🎧', story: '📝', recap: '📈', retouch: '🩹', draft: '🤖', dub: '🎙️', motor: '🦾', aifw: '🧑‍💻', edge: '📟', gauge: '📏', api: '🔗', agent: '🛡️', swap: '🗄️', rack: '🧵', sql: '🔎', dash: '📊', ui: '📱', aiui: '🧩' }
const DESC = { bench: '用万用表找出电路板的故障', poster: '拖动排版，救回一张乱掉的海报', timeline: '剪掉废片，配上画面，剪出一条口播', light: '摆三盏灯，布出客户要的光', pcb: '在双层板上走线、打过孔，做到能打样', fw: '调好按键、状态和亮度，让控制板听话', cad: '看图纸算尺寸，给电路板做个外壳', qc: '在 AI 产品图里找出失真，判断能不能交付', shot: '逐帧检查 AI 镜头，决定截取还是重做', matte: '把产品抠出来，合成到场景里不露破绽', listing: '选对卖点，按平台规范做出能上架的主图', tone: '拉直、调色、裁切，救回一张拍坏的照片', caption: '字幕对准声音，压好音乐，让短片能发布', story: '写好六句台词，画出拍得到的六格分镜', recap: '看曲线和数据，找出视频卖不动的原因', retouch: '框出瑕疵选对修法，把 AI 初稿修到能发布', draft: '给 AI 写清要求，再把它的脚本改到能拍', dub: '听出 AI 配音哪里读错，把一键成片改到能发布', motor: '调 P、I、D，让机械臂又快又稳地停准', aifw: '逐行核对 AI 写的固件，改到能上板', edge: '把识别模型装进单片机，认得准又不卡', gauge: '校准称重和相机，把不良零件一个不漏挑出来', api: '照着文档接通接口，出错也不漏单、不重复', agent: '看懂它的运行记录，定好上限，不让它闯祸', swap: '按工单换掉服务器里坏的部件，别拔错、别停机', rack: '把新服务器放对位置，接好每一条线，再排掉光纤故障', sql: '自己写查询，从四张表里查出对的数', dash: '对照源数据，把 AI 做的看板改到不误导人', ui: '看不清、点不准的手机界面，改到人人能用', aiui: '对照需求，拿掉 AI 编的，补上它漏的' }
const list = ref([])
const daily = ref(null)
const isDaily = ref(false)
const logged = ref(false)
const g = ref(null)
const ans = ref({})
const acts = ref([])
const res = ref(null)
const err = ref('')
const busy = ref(false)
const streakText = ref('')
const all = ref(loadArena(store))
let want = '' // 從鏈接帶入的訓練，等成績載入後再開局（才知道該玩第幾關）

/** 建議玩的一關：第一個還沒過的；全過則為最後一關。 */
const curLv = (sim) => Math.min(clearedLv(all.value[sim]) + 1, 3)
/** 普通局過關後的下一關；今日挑戰和最後一關沒有。 */
const next = computed(() => {
  if (!g.value || !res.value || !res.value.passed || isDaily.value) return null
  const x = list.value.find((i) => i.sim === g.value.sim)
  return (x && x.levels.find((l) => l.n === g.value.level + 1)) || null
})
function pick(sim, l) {
  if (l.open) play(sim, l.n)
  else uni.showToast({ title: '先通过上一关', icon: 'none' })
}

function recText(sim) {
  const r = all.value[sim]
  return r ? `已练 ${r.n} 局 · 最好 ${r.best} 分 · 最高连胜 ${r.max}` : '还没练过'
}
async function play(sim, level = 2) {
  if (busy.value) return
  busy.value = true
  err.value = ''
  playFx('tap', loadSfx(store))
  try {
    const d = await call('POST', `arena/${sim}/new?level=${level}&script=hans`)
    ans.value = emptyAnswer(d.sim, d.data)
    acts.value = []
    res.value = null
    g.value = d
    isDaily.value = sim === 'daily'
    uni.pageScrollTo({ scrollTop: 0, duration: 0 })
  } catch (e) { err.value = e.message } finally { busy.value = false }
}
async function measure(q) {
  const r = (await call('POST', `arena/${g.value.token}/act?script=hans`, q)).act
  if (g.value.sim === 'bench' || g.value.sim === 'gauge') acts.value = [...acts.value, r] // 只有這兩個按測量記錄判分，其餘不必帶回
  return r
}
async function check() {
  if (busy.value) return
  busy.value = true
  err.value = ''
  try {
    const r = await call('POST', `arena/${g.value.token}/check?script=hans`, { answer: ans.value, acts: acts.value.slice(0, 60) })
    const x = recordArena(store, g.value.sim, r)
    const m = r.mine || x // 已登錄用服務端記錄
    all.value = { ...x.all, ...(r.mine ? { [g.value.sim]: m.rec } : {}) }
    const lead = isDaily.value ? '今日挑战完成 · ' : m.up ? (g.value.level < 3 ? '解锁下一关 · ' : '三关全部通过 · ') : ''
    streakText.value = r.passed ? `${lead}连胜 ${m.rec.streak}${m.best ? ' · 刷新最好成绩' : ''}` : '看看下面哪里没做到，再来一局'
    res.value = r
    playFx(r.passed ? 'win' : 'lose', loadSfx(store))
    uni.pageScrollTo({ scrollTop: 0, duration: 0 })
  } catch (e) { err.value = e.message } finally { busy.value = false }
}
function leave() { g.value = null; res.value = null; loadList() }
function goLogin() { uni.navigateTo({ url: '/pages/login/index' }) }
function goSkill() { uni.navigateTo({ url: `/pages/skills/detail?code=${g.value.skill_code}` }) }
async function loadList() {
  logged.value = !!session()
  try {
    const d = await call('GET', 'arena?script=hans')
    list.value = d.items
    daily.value = d.daily
    if (d.recs) all.value = d.recs
  } catch (e) { err.value = e.message }
}
onLoad((q) => { if (q && (ICON[q.sim] || q.sim === 'daily')) want = q.sim })
onShow(async () => { // 登錄後返回時刷新成績
  if (g.value) return
  const w = want
  want = ''
  await loadList()
  if (w) play(w, curLv(w))
})
</script>

<style scoped>
.page { min-height: 100vh; padding: 18px 16px 40px; box-sizing: border-box; background-color: #0a1020; background-size: 100% auto; background-repeat: no-repeat; background-position: top center; color: #fff; display: flex; flex-direction: column; gap: 12px; }
/* M16-8：桌面寬屏內容限寬居中，背景仍鋪滿 */
.page > * { width: 100%; max-width: 560px; margin-left: auto; margin-right: auto; box-sizing: border-box; }
.h1 { font-size: 21px; font-weight: 800; } .p { font-size: 14px; line-height: 1.6; color: #d5deee; } .err { color: #ffb199; font-size: 14px; }
.top { display: flex; justify-content: space-between; align-items: center; } .lk { font-size: 14px; color: #8cc2ff; min-height: 40px; line-height: 40px; flex-shrink: 0; white-space: nowrap; }
.item { min-height: 130px; padding: 16px; border-radius: 18px; background-color: #17203a; background-size: cover; background-position: center 24%; border: 1px solid rgba(255,255,255,.18); display: flex; flex-direction: column; justify-content: flex-end; gap: 4px; box-sizing: border-box; }
.daily { padding: 16px; border-radius: 18px; background: linear-gradient(120deg, #ffd166, #ff9f5a); color: #1a1f26; display: flex; flex-direction: column; gap: 6px; } .dt { display: flex; justify-content: space-between; align-items: center; } .dx { font-size: 13px; font-weight: 800; padding: 3px 10px; border-radius: 10px; background: rgba(26,31,38,.14); } .p.dk { color: #2b2417; } .dn { font-size: 12px; color: #4a3814; }
.it { font-size: 19px; font-weight: 800; } .rec { font-size: 12px; color: #ffd166; } .hero { border-radius: 18px; overflow: hidden; }
.cta { min-height: 50px; border-radius: 14px; background: #ffd166; color: #1a1f26; font-weight: 700; font-size: 16px; display: flex; align-items: center; justify-content: center; } .cta.ghost { background: transparent; border: 1px solid #ffd166; color: #ffd166; box-sizing: border-box; } .cta.off { opacity: .5; }
.cta.next { flex-direction: column; padding: 8px 12px; } .nd { font-size: 12px; font-weight: 500; }
.lvs { display: flex; gap: 8px; margin-top: 8px; } .lv { flex: 1; min-height: 40px; display: flex; align-items: center; justify-content: center; border-radius: 10px; border: 1px solid rgba(255,255,255,.35); background: rgba(10,16,32,.6); font-size: 13px; white-space: nowrap; }
.lv.done { border-color: #5adc96; color: #9fe8b8; } .lv.cur { background: #ffd166; border-color: #ffd166; color: #1a1f26; font-weight: 700; } .lv.lock { color: #a9b4c8; }
</style>
