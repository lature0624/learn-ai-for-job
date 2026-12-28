<!-- 伙伴頁（2026-12-19 M18-4 重做，原社群頁 M8-3）：只突出一件事——在當前這一關求助；下面是進行中的每月挑戰（沒有就不顯示）、
     學習小組、一對一幫扶，再下面是帖子（全部／同一关／我的／類型，按技能篩選）。沒有帖子時不顯示篩選，不編造用戶或留言。
     數據：/api/community/posts、/api/skills/tree（各路線，生成技能篩選項和當前關）、me/journey、challenges、groups/mine。 -->
<template>
  <view class="page g-wide">
    <view class="ask">
      <image class="g-ic ai" :src="cur ? skillIcon(cur.code) : uiIcon('camp')" />
      <text v-if="cur" class="sub">你在闯</text>
      <text class="at">{{ cur ? cur.name : '一起闯，走得更远' }}</text>
      <view class="g-btn w" @click="askHelp">卡住了，问问伙伴</view>
    </view>

    <view v-if="ch" class="card ch" @click="nav(challengeUrl(ch.id))">
      <image class="g-ic ic" :src="uiIcon('trophy')" />
      <view class="cb"><text class="sub">每月挑战 · {{ ch.phaseName }}</text><text class="ct">{{ ch.title }}</text><text class="sub">{{ ch.stateName || ch.skill }}</text></view>
      <text class="go">›</text>
    </view>

    <view v-for="g in groups" :key="g.id" class="card" @click="nav(groupUrl(g.id))">
      <image class="g-ic ic" :src="skillIcon(g.skillCode)" />
      <view class="cb"><text class="ct">{{ g.name }}</text><text class="sub">{{ g.skill }} · {{ g.size }}</text></view>
      <text class="go">›</text>
    </view>
    <view class="duo">
      <view class="qk" @click="goLogged('/pages/groups/index')"><image class="g-ic qi" :src="uiIcon('camp')" /><text>{{ groups.length ? '小组' : '组队闯关' }}</text></view>
      <view class="qk" @click="goLogged('/pages/mentor/index')"><image class="g-ic qi" :src="uiIcon('hero')" /><text>一对一帮扶</text></view>
    </view>
    <view class="duo">
      <view class="qk" @click="setTab(tab === 'work' ? '' : 'work')"><image class="g-ic qi" :src="uiIcon('trophy')" /><text>{{ tab === 'work' ? '看全部帖子' : '看大家的作品' }}</text></view>
      <view class="qk" @click="goLogged('/pages/profile/index?only=portfolio')"><image class="g-ic qi" :src="uiIcon('train')" /><text>发布我的作品</text></view>
    </view>

    <template v-if="items.length || tab || skillIdx">
      <view class="head">
        <picker :range="skills" range-key="name" :value="skillIdx" @change="onSkill"><text class="pick">{{ skills[skillIdx] ? skills[skillIdx].name : '全部技能' }} ›</text></picker>
        <text class="pick" @click="newPost">发帖</text>
      </view>
      <scroll-view scroll-x class="tabs">
        <text v-for="t in tabs" :key="t.id" :class="['chip', { on: tab === t.id }]" @click="setTab(t.id)">{{ t.name }}</text>
      </scroll-view>
      <view v-for="p in items" :key="p.id" class="post" @click="nav(detailUrl(p.id))">
        <view class="row"><text class="title">{{ p.title }}</text><text v-if="p.isFaq" class="tag">常见问题</text></view>
        <text class="ex">{{ p.excerpt }}</text>
        <text class="sub">{{ p.meta }} · {{ p.unit }} {{ p.replies }}</text>
        <text v-if="p.note" class="warn">{{ p.note }}</text>
      </view>
      <text v-if="!loading && !items.length && !err" class="hint">{{ tab === 'mine' ? '你还没有发过帖子' : tab === 'work' ? '还没有作品，来发布第一件' : '还没有帖子' }}</text>
      <view v-if="more" class="more" @click="loadMore">{{ loading ? '加载中…' : '加载更多' }}</view>
    </template>
    <view v-if="err" class="hint err"><text>{{ err }}</text><text class="pick" @click="load(1)"> 重试</text></view>
  </view>
</template>

<script setup>
import { computed, ref } from 'vue'
import { onPullDownRefresh, onShow } from '@dcloudio/uni-app'
import { ROUTES, loadPrefs, treeView } from '../../utils/skills.js'
import { call, requireLogin, session, store } from '../../utils/session.js'
import { FEED_KINDS, KINDS, detailUrl, hasMore, listQuery, postItem, postUrl, skillOptions } from '../../utils/community.js'
import { challengeItem, challengeUrl } from '../../utils/challenge.js'
import { groupItem, groupUrl } from '../../utils/groups.js'
import { feedQuery, feedTabs, pickChallenge } from '../../utils/hero.js'
import { loadGoal, questMap } from '../../utils/goal.js'
import { prereqMap } from '../../utils/starmap.js'
import { skillIcon, uiIcon } from '../../utils/icons.js'

const skills = ref([{ value: '', name: '全部技能' }])
const skillIdx = ref(0)
const tab = ref('')
const cur = ref(null) // 當前關 { code, name }；沒選目標時為 null
const ch = ref(null)
const groups = ref([])
const items = ref([])
const page = ref(1)
const more = ref(false)
const loading = ref(false)
const err = ref('')
const tabs = computed(() => feedTabs(FEED_KINDS, cur.value))
const skillCode = () => (skills.value[skillIdx.value] || {}).value || ''
const trees = {}
let seq = 0
let topSeq = 0

const get = (path) => call('GET', path).catch(() => null)

/** 技能篩選項（只讀一次；失敗不影響列表，下次進來再讀）。 */
async function loadSkills() {
  if (skills.value.length > 1) return
  const list = await Promise.all(ROUTES.map(({ id }) => get(`skills/tree?route=${id}&script=hans`)))
  if (list.some((t) => !t)) return
  ROUTES.forEach((r, i) => { trees[r.id] = list[i] })
  skills.value = skillOptions(list)
}

/** 當前關：登錄後取路徑接口的下一關，未登錄按地圖第一個未過的關。 */
async function findCur() {
  const g = loadGoal(store)
  const p = loadPrefs(store)
  const route = g ? g.route : p ? p.routes[0] : ''
  if (!route) return null
  const q = `route=${route}&region=${p ? p.region : 'mainland'}&script=hans`
  if (session()) {
    const j = await get(`me/journey?${q}`)
    if (j) return j.next ? { code: j.next.code, name: j.next.name } : null
  }
  const t = trees[route] || (await get(`skills/tree?${q}`))
  const n = t && questMap(treeView(t), prereqMap(t)).nowNode
  return n ? { code: n.code, name: n.name } : null
}

/** 上半頁：當前關、挑戰、小組；各自失敗時不顯示。 */
async function loadTop() {
  const my = ++topSeq
  const [c, cs, gs] = await Promise.all([findCur(), get('challenges?script=hans'), session() ? get('groups/mine?script=hans') : null])
  if (my !== topSeq) return
  cur.value = c
  const x = pickChallenge(cs && cs.items)
  ch.value = x ? challengeItem(x) : null
  groups.value = ((gs && gs.items) || []).map(groupItem)
  if (!c && tab.value === 'same') setTab('')
}

/** 讀第 n 頁；n=1 時替換列表。切換篩選後丟棄舊請求的結果。 */
async function load(n = 1) {
  const my = ++seq
  loading.value = true
  try {
    const r = await call('GET', 'community/posts?' + listQuery(feedQuery(tab.value, skillCode(), cur.value, n)))
    if (my !== seq) return
    const list = r.items.map(postItem)
    items.value = n === 1 ? list : items.value.concat(list)
    page.value = n
    more.value = hasMore(r)
    err.value = ''
  } catch (e) {
    if (my !== seq) return
    err.value = e.message
    if (n === 1) items.value = []
  } finally {
    if (my === seq) loading.value = false
  }
}

function loadMore() { if (!loading.value) load(page.value + 1) }
function onSkill(e) {
  skillIdx.value = Number(e.detail.value)
  if (tab.value === 'same') tab.value = ''
  load()
}
/** 切換篩選；「我的帖子」需登錄。 */
function setTab(t) {
  if (t === 'mine' && !requireLogin('/pages/community/index')) return
  tab.value = t
  if (t === 'same') skillIdx.value = 0
  load()
}
function nav(url) { uni.navigateTo({ url }) }
function goLogged(url) { if (requireLogin(url)) nav(url) }
/** 求助：預填當前關和「技能问答」。 */
function askHelp() { goLogged(postUrl(cur.value ? cur.value.code : '', 'qa')) }
/** 發帖：帶上當前篩選的技能和類型。 */
function newPost() {
  const f = feedQuery(tab.value, skillCode(), cur.value, 1)
  goLogged(postUrl(f.skill, KINDS.some((k) => k.value === f.kind) ? f.kind : ''))
}

onShow(() => {
  if (tab.value === 'mine' && !session()) tab.value = ''
  loadSkills()
  loadTop()
  load()
})
onPullDownRefresh(async () => {
  await Promise.all([loadTop(), load()])
  uni.stopPullDownRefresh()
})
</script>

<style scoped>
.page { min-height: 100vh; background: radial-gradient(circle at 50% 0, #24356b, #0b1226 520px); color: var(--text); padding: 1px 0 32px; box-sizing: border-box; }
.ask { margin: 14px 16px 0; padding: 22px 16px 24px; border-radius: 20px; background: var(--panel); border: 1px solid var(--gold-edge); display: flex; flex-direction: column; align-items: center; gap: 6px; } .ai { width: 96px; height: 96px; } .at { font-size: 22px; font-weight: 900; text-align: center; line-height: 1.3; } .w { margin-top: 10px; width: 260px; max-width: 100%; }
.sub { font-size: 13px; color: var(--mut); line-height: 1.5; }
.card { margin: 12px 16px 0; padding: 12px 14px; border-radius: 16px; background: var(--panel); border: 1px solid var(--line); display: flex; align-items: center; gap: 12px; } .ch { background: var(--tint); } .ic { width: 52px; height: 52px; } .cb { flex: 1; min-width: 0; display: flex; flex-direction: column; } .ct { font-size: 16px; font-weight: 800; line-height: 1.4; } .go { font-size: 22px; color: var(--mut); }
.duo { margin: 12px 16px 0; display: flex; gap: 10px; } .qk { flex: 1; min-width: 0; min-height: 60px; padding: 6px 10px; border-radius: 16px; background: var(--panel); border: 1px solid var(--line); display: flex; align-items: center; gap: 10px; font-size: 15px; font-weight: 700; box-sizing: border-box; } .qi { width: 42px; height: 42px; }
.head { margin: 18px 16px 0; display: flex; justify-content: space-between; gap: 12px; } .pick { display: inline-block; min-height: 40px; line-height: 40px; font-size: 14px; color: var(--link); }
.tabs { margin: 0 16px; width: auto; white-space: nowrap; } .chip { display: inline-flex; align-items: center; min-height: 40px; padding: 0 14px; margin-right: 8px; border-radius: 20px; background: var(--panel); border: 1px solid var(--line); font-size: 13px; box-sizing: border-box; } .chip.on { border-color: var(--gold); color: var(--gold); font-weight: 700; }
.post { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 16px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 6px; } .row { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; } .title { font-size: 16px; font-weight: 700; line-height: 1.5; } .ex { font-size: 14px; line-height: 1.6; }
.tag { flex-shrink: 0; font-size: 12px; padding: 1px 8px; border-radius: 8px; background: var(--gold-soft); color: var(--gold); } .warn { font-size: 13px; color: var(--gold); }
.hint { display: block; margin: 20px 16px; color: var(--mut); font-size: 14px; text-align: center; } .hint.err { color: var(--bad); } .more { margin: 12px 16px; min-height: 44px; line-height: 44px; text-align: center; font-size: 14px; color: var(--link); }
</style>
