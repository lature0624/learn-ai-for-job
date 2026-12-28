<!-- M18-3 考後頁主卡（2026-12-19，用戶：成功要有成就感和收穫；失敗要及時鼓勵、講解，給學習資料和伙伴互動）。
     過關：彩帶、收穫清單、下一關、分享；沒過：先列做對的，再講最該補的一兩點，給 2 條學習視頻、訓練場、伙伴求助和同技能近期帖子。
     帖子只顯示真實數據，沒有就只留求助入口。逐項明細在作答頁的「看详细讲评」裡。
     M20（2026-12-28，用戶）：過或不過，第一眼都看到離目標多遠、比上次的進步、這項技能的招聘需求；過關後可放上自己的作品鏈接。 -->
<template>
  <view class="oc">
    <template v-if="o && o.kind === 'pass'">
      <view v-if="fx" class="cf"><text v-for="i in 28" :key="i" class="p" :style="piece(i)" /></view>
      <view class="box">
        <view v-for="(x, i) in o.loot" :key="x.text" class="loot" :style="{ animationDelay: 0.25 + i * 0.25 + 's' }">
          <image class="g-ic ic" :src="uiIcon(x.icon)" /><view class="bd"><text class="nm">{{ x.text }}</text><text v-if="x.sub" class="s">{{ x.sub }}</text></view>
        </view>
      </view>
      <view v-if="dist" class="box"><DistanceBox :d="dist" @open="openSkill" /></view>
      <view v-if="j && j.next" class="g-btn main" @click="goNext">{{ j.next.code === a.skill_code ? '乘胜追击，再过一题' : j.next.label }}</view>
      <view v-else class="g-btn main" @click="goMap">回到地图</view>
      <view class="g-btn line" @click="addWork">放上我的作品</view>
      <view class="g-btn line" @click="share">{{ badge ? '分享勋章' : '分享给朋友' }}</view>
    </template>

    <template v-else-if="o">
      <view v-if="dist" class="box"><DistanceBox :d="dist" @open="openSkill" /></view>
      <view v-if="o.good" class="box good">
        <text class="nm">✓ 做对了 {{ o.good }} / {{ o.all }}</text>
        <text v-if="o.goodNames.length" class="s">{{ o.goodNames.join('、') }}</text>
      </view>
      <view v-if="o.weak.length" class="box">
        <text class="h">先补这{{ o.weak.length === 1 ? '一处' : '两处' }}</text>
        <view v-for="w in o.weak" :key="w.name" class="weak"><text class="nm">{{ w.name }}</text><text v-if="w.tip" class="tip">{{ w.tip }}</text></view>
      </view>
      <view v-if="links.length" class="box">
        <text class="h">看这个补上</text>
        <view v-for="l in links" :key="l.id" class="row" @click="openLink(l)"><text class="pl">▶</text><view class="bd"><text class="nm">{{ l.title }}</text><text class="s">{{ l.meta }}</text></view></view>
      </view>
      <view class="g-btn main" @click="main.go">{{ main.label }}</view>
      <view v-if="main.kind !== 'retry' && canRetry" class="g-btn line" @click="goNext">再挑战一次</view>
      <template v-else-if="j && !canRetry">
        <view v-if="main.kind !== 'map'" class="g-btn line" @click="goMap">去闯下一关</view>
        <text v-if="j.next && j.next.sub" class="s mid">{{ j.next.sub }}</text>
      </template>
      <view class="box">
        <view class="row ask" @click="ask"><image class="g-ic ic" :src="uiIcon('camp')" /><text class="nm bd">问问伙伴</text><text class="go">›</text></view>
        <view v-for="p in posts" :key="p.id" class="row post" @click="openPost(p.id)"><view class="bd"><text class="nm">{{ p.title }}</text><text class="s">{{ p.replies }} 条回复</text></view><text class="go">›</text></view>
      </view>
    </template>

    <template v-else>
      <view v-if="r && (r.waitNote || r.void)" class="box"><text class="tip">{{ r.waitNote || r.reason }}</text></view>
      <view class="g-btn main" @click="goMap">回到地图</view>
    </template>
    <text v-if="err" class="s mid" @click="load">{{ err }}，点此重试</text>
  </view>
</template>

<script setup>
import { siteOrigin, openOut } from '../utils/net.js'
import { computed, ref, watch } from 'vue'
import { call } from '../utils/session.js'
import { journeyView } from '../utils/journey.js'
import DistanceBox from './DistanceBox.vue'
import { distance, helpTitle, outcome, passShareText } from '../utils/goal.js'
import { uiIcon } from '../utils/icons.js'
import { linksView, topLinks } from '../utils/links.js'
import { detailUrl, listQuery, postItem, postUrl } from '../utils/community.js'
import { practiceUrl } from '../utils/practice.js'
import { testPageUrl } from '../utils/test.js'
import { coopUrl } from '../utils/mcp.js'
import { ARENA_OF, arenaUrl } from '../utils/sim.js'
import { browserEnv, shouldAnimate } from '../utils/sfx.js'

const props = defineProps({ a: { type: Object, required: true }, r: { type: Object, default: null }, report: { type: Object, default: null }, region: { type: String, default: 'mainland' } })
const raw = ref(null)
const links = ref([])
const posts = ref([])
const practiceN = ref(0)
const coop = ref(false)
const err = ref('')
const fx = shouldAnimate(browserEnv())
const code = computed(() => props.a.skill_code)
const j = computed(() => journeyView(raw.value))
const o = computed(() => outcome(props.r, j.value, props.report, props.a.choice))
const dist = computed(() => distance(raw.value, j.value))
const skillName = computed(() => {
  for (const t of (raw.value && raw.value.tree.tiers) || []) for (const s of t.skills) if (s.code === code.value) return s.name
  return props.a.title
})
const badge = computed(() => !['', 'not_started', 'passed_1'].includes((props.a.report && props.a.report.stage && props.a.report.stage.code) || '')) // 平台初評以上才有可公開驗證的勳章
const canRetry = computed(() => !!(j.value && j.value.next && j.value.next.action === 'test'))
const main = computed(() => {
  if (props.a.qtype === 'mcp_task' && coop.value) return { kind: 'coop', label: '和 AI 再练一题', go: () => uni.navigateTo({ url: coopUrl(code.value) }) }
  if (ARENA_OF[code.value]) return { kind: 'arena', label: '去训练场再练', go: () => uni.navigateTo({ url: arenaUrl(ARENA_OF[code.value]) }) }
  if (practiceN.value) return { kind: 'practice', label: '做几道练习', go: () => uni.navigateTo({ url: practiceUrl(code.value) }) }
  if (canRetry.value) return { kind: 'retry', label: '再挑战一次', go: goNext }
  return { kind: 'map', label: '回到地图', go: goMap }
})

/** 讀路徑；沒過時再讀學習視頻、練習和同技能帖子（這三項讀不到就不顯示）。 */
async function load() {
  const r = props.r
  if (!r || r.pending || r.void) return
  err.value = ''
  const c = encodeURIComponent(code.value)
  const jobs = [call('GET', `test/attempts/${props.a.id}/journey?region=${props.region}&script=hans`).then((d) => { raw.value = d }).catch((e) => { err.value = e.message })]
  if (!r.passed) {
    jobs.push(call('GET', `skills/${c}/links?script=hans`).then((d) => { links.value = topLinks(linksView(d)) }).catch(() => {}))
    jobs.push(call('GET', `skills/${c}/practice`).then((d) => { practiceN.value = (d.items || []).length; coop.value = !!d.coop }).catch(() => {}))
    jobs.push(call('GET', `community/posts?${listQuery({ skill: code.value })}`).then((d) => { posts.value = (d.items || []).map(postItem).filter((p) => !p.note && !p.mine).slice(0, 2) }).catch(() => {}))
  }
  await Promise.all(jobs)
}
watch(() => [props.a.id, props.a.status, !!(props.r && props.r.pending)], load, { immediate: true })

const COLORS = ['#ffd166', '#6fe3a0', '#8cc2ff', '#ff9b8f', '#d5a6ff']
/** 彩帶：位置和節奏按序號固定算出，不用隨機數。 */
const piece = (i) => ({ left: `${(i * 37) % 100}%`, background: COLORS[i % 5], animationDelay: `${(i % 9) * 0.12}s`, animationDuration: `${2 + (i % 5) * 0.35}s` })

function goNext() {
  const n = j.value.next
  if (n.action === 'test') return uni.redirectTo({ url: testPageUrl(n.code, props.region) })
  uni.navigateTo({ url: `/pages/skills/detail?code=${encodeURIComponent(n.code)}&region=${props.region}` })
}
function openSkill(c) { uni.navigateTo({ url: `/pages/skills/detail?code=${encodeURIComponent(c)}&region=${props.region}` }) }
function addWork() { uni.navigateTo({ url: `/pages/profile/index?add=portfolio&skill=${encodeURIComponent(code.value)}` }) }
function goMap() { uni.switchTab({ url: '/pages/skills/index' }) }
function openPost(id) { uni.navigateTo({ url: detailUrl(id) }) }
function ask() { uni.navigateTo({ url: postUrl(code.value, 'qa', helpTitle(skillName.value, o.value, !!props.r.choice)) }) }
/** 先開新窗口（避免被攔截），再記看過。 */
function openLink(l) {
  // #ifdef H5
  openOut(l.url)
  // #endif
  // #ifndef H5
  uni.setClipboardData({ data: l.url })
  // #endif
  call('POST', `links/${l.id}/view`).catch(() => {})
}
/** 有勳章時去勳章頁生成可驗證的分享；否則用系統分享，不支持就複製文字。 */
function share() {
  if (badge.value) return uni.navigateTo({ url: '/pages/me/honors' })
  const text = passShareText(skillName.value, j.value, siteOrigin())
  if (typeof navigator !== 'undefined' && navigator.share) return navigator.share({ text }).catch(() => {})
  uni.setClipboardData({ data: text, success: () => uni.showToast({ title: '已复制，去粘贴给朋友', icon: 'none' }) })
}
</script>

<style scoped>
.oc { position: relative; margin: 14px 16px 0; display: flex; flex-direction: column; gap: 12px; }
.box { padding: 14px; border-radius: 16px; background: var(--panel); border: 1px solid var(--line); display: flex; flex-direction: column; gap: 10px; } .box.good { background: var(--ok-soft); border-color: var(--ok); gap: 4px; } .good .nm { color: var(--ok); }
.h { font-size: 17px; font-weight: 800; } .nm { font-size: 15px; font-weight: 700; line-height: 1.5; } .s { font-size: 13px; line-height: 1.5; color: var(--mut); } .mid { text-align: center; } .tip { font-size: 14px; line-height: 1.6; color: var(--text); }
.bd { flex: 1; min-width: 0; display: flex; flex-direction: column; overflow-wrap: anywhere; } .ic { width: 44px; height: 44px; } .go { color: var(--mut); font-size: 20px; }
.loot { display: flex; align-items: center; gap: 12px; animation: up .45s ease-out both; } @keyframes up { from { opacity: 0; transform: translateY(16px) scale(.94); } }
.weak { padding-left: 12px; border-left: 4px solid var(--gold); display: flex; flex-direction: column; gap: 4px; }
.row { display: flex; align-items: center; gap: 12px; min-height: 48px; } .post { padding-top: 10px; border-top: 1px solid var(--line); }
.pl { width: 36px; height: 36px; border-radius: 50%; background: var(--tint); color: var(--gold); display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
.cf { position: fixed; inset: 0; overflow: hidden; pointer-events: none; z-index: 20; } .p { position: absolute; top: -16px; width: 9px; height: 15px; border-radius: 2px; animation: fall 2.4s ease-in both; } @keyframes fall { to { transform: translateY(105vh) rotate(720deg); opacity: .2; } }
@media (prefers-reduced-motion: reduce) { .loot { animation: none; } }
</style>
