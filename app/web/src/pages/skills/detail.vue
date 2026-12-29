<!-- 技能詳情頁（2026-12-01 M2-3，F-SKL-2）：當前狀態和各來源、市場依據（兩地份數＋可展開原句）、驗證方式與評分要點、
     地區默認工具、學習視頻鏈接區（2026-12-02 M5-4：/api/skills/{code}/links；M5-5 收藏）、測試入口、常見問題（2026-12-02 M8-3）。數據：/api/skills/{code}?script=hans。 -->
<template>
  <view class="page g-wide">
    <view v-if="error" class="card err">
      <text>加载失败：{{ error }}</text>
      <view class="link" @click="load">重试</view>
    </view>
    <view v-if="!d && !error" class="hint">加载中…</view>

    <template v-if="d">
      <view class="lv">
        <image class="g-ic li-big" :src="skillIcon(d.code)" />
        <text class="h1">{{ d.name }}</text>
        <view class="stars"><text v-for="i in 3" :key="i" :class="['star', { on: i <= stars }]">★</text></view>
        <text v-if="d.status === 'coming_soon'" class="soon">即将开放</text>
      </view>

      <!-- M17-12 複核：只給本人看原因；一道模擬操作，不佔測試次數 -->
      <view v-if="rc" class="card rck">
        <text class="rck-t">{{ rc.label }}</text>
        <text class="small">{{ rc.reason }}。{{ rc.text }}</text>
        <text class="small">雇主只会看到「验证更新中」，看不到原因。</text>
        <view v-if="rc.can_start" class="xbtn" @click="goRecheck">开始复核</view>
        <text v-else class="small">{{ fmtBeijing(rc.next_at) }} 后可再次复核</text>
        <textarea v-model="rcNote" class="rck-n" maxlength="300" placeholder="也可以先说明情况（300 字内）。平台核对后认为成立，可以免去复核" />
        <view class="link" @click="sendNote">{{ rc.note ? '更新说明' : '提交说明' }}</view>
      </view>

      <!-- M18 三步：學 → 練 → 考（2026-12-19） -->
      <view class="stepc">
        <view class="sh"><image class="g-ic si" :src="uiIcon('learn')" /><text class="st">学</text></view>
        <view v-for="l in topLinks" :key="'t' + l.id" class="vid" @click="openLink(l)"><text class="vp">▶</text><view class="vb"><text class="vt">{{ l.title }}</text><text class="small">{{ l.meta }}</text></view></view>
        <view v-for="x in d.courses || []" :key="x.url" class="vid" @click="openCourse(x.url)"><text class="vp">文</text><view class="vb"><text class="vt">{{ x.name }}</text><text class="small">{{ x.by }} · {{ x.lang }} · 免费</text></view></view>
        <text v-if="!topLinks.length" class="small">{{ (d.learn_topics || []).join('、') }}</text>
      </view>
      <view v-if="coop || ARENA_OF[d.code] || practiceN" class="stepc">
        <view class="sh"><image class="g-ic si" :src="uiIcon('train')" /><text class="st">练</text></view>
        <view v-if="coop" :class="['g-btn', { line: tq.canStart }]" @click="goCoop">和 AI 练一题</view>
        <view v-if="ARENA_OF[d.code] || practiceN" class="two">
          <view v-if="ARENA_OF[d.code]" :class="['g-btn', { line: tq.canStart || coop }]" @click="goArena">进训练场</view>
          <view v-if="practiceN" :class="['g-btn', { line: tq.canStart || coop || ARENA_OF[d.code] }]" @click="goPractice">刷题 · {{ practiceN }} 组</view>
        </view>
      </view>
      <view :class="['stepc', { gold: tq.canStart }]">
        <view class="sh"><image class="g-ic si" :src="uiIcon('exam')" /><text class="st">考</text><text v-if="d.verify.needs_desktop" class="pc">需电脑</text></view>
        <text v-if="d.test && d.test.notice" class="rule">{{ d.test.notice }}</text>
        <view :class="['cta', 'g-btn', { off: !tq.canStart }]" @click="goTest">{{ tq.canStart && tq.label === '开始测试' ? '开始挑战' : tq.label }}</view>
        <text v-if="!tq.canStart && tq.note" class="note">{{ tq.note }}</text>
        <view v-if="tq.exchange" class="xbtn" @click="exchange">用 {{ tq.exchange.cost }} 积分兑换 1 次</view>
        <text v-if="lastText" class="note link-t" @click="goLast">{{ lastText }} · 查看结果</text>
      </view>
      <view class="stepc ask" @click="askQuestion"><image class="g-ic si" :src="uiIcon('camp')" /><text class="at">卡住了？问问伙伴</text><text class="vp">›</text></view>

      <view class="more" @click="showMore = !showMore">{{ showMore ? '收起' : '过关标准、更多视频和讨论' }}</view>
      <template v-if="showMore">
      <!-- 招聘原句 -->
      <template v-if="basis.quotes.length">
        <view class="h2">雇主怎么说</view>
        <view class="card">
          <view v-for="(q, i) in basis.quotes.slice(0, 3)" :key="i" class="quote">
            <text class="qtext">“{{ q.zh || q.text }}”</text>
            <text class="small">{{ q.meta }}</text>
          </view>
        </view>
      </template>

      <!-- 怎樣驗證 -->
      <view class="h2">过关标准</view>
      <view class="card">
        <view class="kv"><text class="muted">要过</text><text>{{ d.verify.text }}</text></view>
        <view v-if="d.updated_on" class="kv"><text class="muted">内容更新于</text><text class="rule">{{ d.updated_on }}</text></view>
        <view v-for="(x, i) in examRules" :key="'x' + i" class="kv"><text class="muted">{{ i ? '' : '考试规则' }}</text><text class="rule">{{ x }}</text></view>
        <view v-if="d.verify.kit" class="kv"><text class="muted">需自备</text><text>{{ d.verify.kit }}</text></view>
        <view v-if="d.tools.length" class="kv"><text class="muted">常用工具</text><text>{{ d.tools.join('、') }}</text></view>
        <text class="muted sub">看这几点</text>
        <text v-for="(x, i) in d.rubric" :key="'r' + i" class="li">· {{ x }}</text>
        <text class="muted sub">需提交</text>
        <text v-for="(x, i) in d.evidence" :key="'e' + i" class="li">· {{ x }}</text>
        <template v-if="d.prereqs.length">
          <text class="muted sub">需先通过</text>
          <view v-for="p in d.prereqs" :key="p.code" class="link" @click="openSkill(p.code)">{{ p.name }} ›</view>
        </template>
      </view>

      <!-- 學習視頻鏈接（M5-4：新推荐／推荐／已下沉、點讚點踩、點開記看過、新增、舉報） -->
      <view class="h2">学习视频</view>
      <view class="card lk">
        <view v-if="lk.perm.logged_in && !lk.perm.in_goal" class="row goal">
          <text class="small">{{ lk.perm.vote_hint }}</text>
          <text class="btn-s" @click="joinGoal">加入目标</text>
        </view>
        <text v-if="lkError" class="err-t">{{ lkError }}</text>

        <template v-for="sec in lkSections" :key="sec.key">
          <view v-if="sec.items.length" class="sec">
            <view v-if="sec.key === 'sunk'" class="link" @click="showSunk = !showSunk">
              {{ showSunk ? '收起已下沉' : `已下沉（${sec.items.length}）` }}
            </view>
            <text v-else class="sec-t">{{ sec.name }}</text>
            <template v-if="sec.key !== 'sunk' || showSunk">
              <view v-for="l in sec.items" :key="l.id" :class="['lk-item', { sunk: sec.key === 'sunk' }]">
                <text class="lk-title" @click="openLink(l)">{{ l.title }}</text>
                <text class="small">{{ l.meta }}</text>
                <text v-if="l.dead" class="warn-t">链接可能已失效</text>
                <text class="lk-reason">{{ l.reason }}</text>
                <view class="lk-act">
                  <text v-if="l.mine" class="small">我推荐的 · 赞 {{ l.up }} · 踩 {{ l.down }} · 收藏 {{ l.favs }}</text>
                  <template v-else>
                    <text :class="['vote', { on: l.myVote === 1 }]" @click="doVote(l, 1)">赞 {{ l.up }}</text>
                    <text :class="['vote', { on: l.myVote === -1 }]" @click="doVote(l, -1)">踩 {{ l.down }}</text>
                    <text :class="['vote', { on: l.myFav }]" @click="doFav(l)">{{ l.myFav ? '已收藏' : '收藏' }} {{ l.favs }}</text>
                    <text class="rep" @click="doReport(l)">{{ l.reported ? '已举报' : '举报' }}</text>
                  </template>
                </view>
              </view>
            </template>
          </view>
        </template>

        <template v-if="!lk.total">
          <text class="small">还没有视频，可以找这些：</text>
          <text v-for="(x, i) in d.learn_topics" :key="'l' + i" class="li">· {{ x }}</text>
        </template>

        <template v-if="lk.hidden.length">
          <text class="muted sub">我推荐的（未展示）</text>
          <view v-for="h in lk.hidden" :key="'h' + h.id" class="kv"><text class="small">{{ h.title }}</text><text class="small">{{ h.status }}</text></view>
        </template>

        <!-- 新增 -->
        <view v-if="lk.perm.can_add && !showForm" class="btn-o" @click="showForm = true">推荐视频</view>
        <text v-else-if="!lk.perm.can_add" class="small">{{ lk.perm.add_hint }}</text>
        <view v-if="showForm" class="form">
          <text class="muted">视频链接（B站、抖音、小红书、视频号、西瓜、腾讯视频、YouTube）</text>
          <input v-model="form.url" class="ipt" placeholder="粘贴视频链接" maxlength="1000" />
          <text class="muted">标题</text>
          <input v-model="form.title" class="ipt" placeholder="4–80 字" maxlength="80" />
          <view class="kv">
            <text class="muted">语言</text>
            <picker :range="LANG_OPTIONS" range-key="name" :value="langIdx" @change="onLang">
              <text class="pick">{{ LANG_OPTIONS[langIdx].name }} ›</text>
            </picker>
          </view>
          <view class="kv">
            <text class="muted">时长（分钟）</text>
            <input v-model="form.minutes" class="ipt short" type="number" placeholder="如 12" />
          </view>
          <view class="kv">
            <text class="muted">免费观看</text>
            <switch :checked="form.is_free" @change="(e) => (form.is_free = e.detail.value)" />
          </view>
          <text class="muted">推荐理由</text>
          <textarea v-model="form.reason" class="ta" placeholder="10–300 字：讲了什么、适合谁、哪段最有用；不要留联系方式" maxlength="300" />
          <text v-if="formError" class="err-t">{{ formError }}</text>
          <view class="row">
            <text class="link" @click="showForm = false">取消</text>
            <view :class="['btn-s', { off: busy }]" @click="submitLink">{{ busy ? '提交中…' : '提交' }}</view>
          </view>
        </view>
      </view>

      <template v-if="d.my">
        <view class="h2">我的记录</view>
        <view class="card">
          <view v-for="x in sources" :key="x.name" class="kv"><text class="muted">{{ x.name }}</text><text>{{ x.text }}</text></view>
          <text v-if="d.my.peer_pending" class="muted">{{ d.my.peer_pending.text }}</text>
          <text v-if="tq.usage" class="muted">{{ tq.usage }}</text>
        </view>
      </template>

      <!-- 常見問題（M8-3：管理員從社群技能問答中標記；可去社群提問） -->
      <view class="h2">常见问题</view>
      <view class="card faq">
        <text v-if="faqErr" class="err-t">{{ faqErr }}</text>
        <view v-for="f in faqs" :key="f.id" class="faq-item" @click="openPost(f.id)">
          <text class="faq-q">{{ f.title }}</text>
          <text class="small">{{ f.body }}</text>
        </view>
        <view class="row">
          <text class="link" @click="openCommunity">看社群讨论 ›</text>
          <view class="btn-s" @click="askQuestion">去社群提问</view>
        </view>
      </view>
      </template>
    </template>
  </view>
</template>

<script setup>
import { openOut } from '../../utils/net.js'
import { ref, computed, watch } from 'vue'
import { fmtBeijing } from '../../utils/test.js'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { basisView, sourcesView, stageLevel } from '../../utils/skills.js'
import { skillIcon, uiIcon } from '../../utils/icons.js'
import { testPageUrl, quotaView, lastAttemptText, resultPageUrl } from '../../utils/test.js'
import { ARENA_OF, arenaUrl } from '../../utils/sim.js'
import { practiceUrl } from '../../utils/practice.js'
import { coopUrl } from '../../utils/mcp.js'
import { detailUrl as postDetailUrl, faqView, postUrl } from '../../utils/community.js'
import { LANG_OPTIONS, REPORT_REASONS, applyFav, applyVote, emptyForm, linksView, nextVote, topLinks as pickTop, validateForm } from '../../utils/links.js'

const code = ref('')
const region = ref('mainland')
const d = ref(null)
const error = ref('')
const showMore = ref(false) // M18：次要內容默認收起

const basis = computed(() => basisView(d.value && d.value.market))
const stars = computed(() => (d.value && d.value.my ? Math.min(3, stageLevel(d.value.my.stage)) : 0))
const sources = computed(() => sourcesView(d.value && d.value.my))

async function load() {
  if (!code.value) return
  error.value = ''
  try {
    d.value = await call('GET', `skills/${encodeURIComponent(code.value)}?region=${region.value}&script=hans`)
    uni.setNavigationBarTitle({ title: d.value.tier_name })
  } catch (e) {
    error.value = e.message
  }
  loadLinks()
  loadFaq()
  loadPractice()
}

// ---------- 練習入口（M13-2f） ----------
const practiceN = ref(0)
const coop = ref(false) // M19-4：有協作題練習

/** 讀該技能練習題組數；失敗時不顯示入口。 */
async function loadPractice() {
  try {
    const r = await call('GET', `skills/${encodeURIComponent(code.value)}/practice`)
    practiceN.value = (r.items || []).length
    coop.value = !!r.coop
  } catch (e) {
    practiceN.value = 0
    coop.value = false
  }
}
function goArena() {
  uni.navigateTo({ url: arenaUrl(ARENA_OF[d.value.code]) })
}

function goCoop() {
  uni.navigateTo({ url: coopUrl(code.value) })
}

function goPractice() {
  uni.navigateTo({ url: practiceUrl(code.value) })
}

// ---------- 常見問題（M8-3） ----------
const faqs = ref([])
const faqErr = ref('')

/** 讀該技能的常見問題（不需登錄）。 */
async function loadFaq() {
  try {
    faqs.value = faqView(await call('GET', `skills/${encodeURIComponent(code.value)}/faq?script=hans`))
    faqErr.value = ''
  } catch (e) {
    faqErr.value = '常见问题加载失败：' + e.message
  }
}
function openPost(id) {
  uni.navigateTo({ url: postDetailUrl(id) })
}
/** 社群是底部入口頁，不能帶參數，直接切過去。 */
function openCommunity() {
  uni.switchTab({ url: '/pages/community/index' })
}
/** 去社群提問：預選本技能、技能問答類型；需登錄。 */
function askQuestion() {
  const url = postUrl(code.value, 'qa')
  if (!requireLogin(url)) return
  uni.navigateTo({ url })
}

// ---------- 學習視頻鏈接（M5-4） ----------
const lk = ref(linksView(null))
const lkError = ref('')
const showSunk = ref(false)
const showForm = ref(false)
const form = ref(emptyForm())
const formError = ref('')
const busy = ref(false)
const lkSections = computed(() => [
  { key: 'fresh', name: '新推荐（7 天内）', items: lk.value.fresh },
  { key: 'main', name: '推荐', items: lk.value.main },
  { key: 'sunk', name: '已下沉', items: lk.value.sunk },
])
const topLinks = computed(() => pickTop(lk.value))
const langIdx = computed(() => Math.max(0, LANG_OPTIONS.findIndex((x) => x.value === form.value.lang)))

/** 讀鏈接列表（不需登錄）。 */
async function loadLinks() {
  try {
    lk.value = linksView(await call('GET', `skills/${encodeURIComponent(code.value)}/links?script=hans`))
    lkError.value = ''
  } catch (e) {
    lkError.value = '学习视频加载失败：' + e.message
  }
}

/** 點開鏈接：先在新窗口打開（同步，避免被攔截），再記看過。 */
function openLink(l) {
  // #ifdef H5
  openOut(l.url)
  // #endif
  // #ifndef H5
  uni.setClipboardData({ data: l.url })
  // #endif
  call('POST', `links/${l.id}/view`).catch(() => {})
}

/** 打開外部圖文課程（M17-5b）。 */
function openCourse(url) {
  // #ifdef H5
  openOut(url)
  // #endif
  // #ifndef H5
  uni.setClipboardData({ data: url })
  // #endif
}

/** 替換列表裡的一條鏈接。 */
function patchItem(id, fn) {
  const v = lk.value
  const m = (arr) => arr.map((x) => (x.id === id ? fn(x) : x))
  lk.value = { ...v, fresh: m(v.fresh), main: m(v.main), sunk: m(v.sunk) }
}

function toast(title) {
  uni.showToast({ title, icon: 'none' })
}

/** 點讚／點踩（再點撤回）。 */
async function doVote(l, v) {
  if (!requireLogin(`/pages/skills/detail?code=${code.value}&region=${region.value}`)) return
  if (!lk.value.perm.can_vote) return toast(lk.value.perm.vote_hint || '暂不能投票')
  try {
    const res = await call('POST', `links/${l.id}/vote?script=hans`, { value: nextVote(l.myVote, v) })
    patchItem(l.id, (x) => applyVote(x, res))
  } catch (e) {
    toast(e.message)
  }
}

/** 收藏／取消收藏（登錄即可，不需加入目標；M5-5）。 */
async function doFav(l) {
  if (!requireLogin(`/pages/skills/detail?code=${code.value}&region=${region.value}`)) return
  try {
    const res = await call('POST', `links/${l.id}/favorite?script=hans`, { on: !l.myFav })
    patchItem(l.id, (x) => applyFav(x, res))
  } catch (e) {
    toast(e.message)
  }
}

/** 舉報：選原因後提交；達閾值後該鏈接隱藏。 */
function doReport(l) {
  if (l.reported) return toast('你已经举报过这个链接')
  if (!requireLogin(`/pages/skills/detail?code=${code.value}&region=${region.value}`)) return
  uni.showActionSheet({
    itemList: REPORT_REASONS.map((x) => x.name),
    success: async (r) => {
      try {
        const res = await call('POST', `links/${l.id}/report?script=hans`, { reason: REPORT_REASONS[r.tapIndex].value })
        toast(res.hidden ? '已举报，该链接已隐藏待审核' : '已举报，感谢反馈')
        if (res.hidden) loadLinks()
        else patchItem(l.id, (x) => ({ ...x, reported: true }))
      } catch (e) {
        toast(e.message)
      }
    },
  })
}

/** 把技能加入目標（投票資格）。 */
async function joinGoal() {
  try {
    await call('PUT', `skills/${encodeURIComponent(code.value)}/goal?script=hans`, { in_goal: true })
    toast('已加入目标')
    loadLinks()
  } catch (e) {
    toast(e.message)
  }
}

function onLang(e) {
  form.value.lang = LANG_OPTIONS[Number(e.detail.value)].value
}

/** 提交新增鏈接。 */
async function submitLink() {
  if (busy.value) return
  const chk = validateForm(form.value)
  if (!chk.ok) { formError.value = chk.msg; return }
  busy.value = true
  formError.value = ''
  try {
    await call('POST', `skills/${encodeURIComponent(code.value)}/links?script=hans`, chk.body)
    toast('已提交，感谢推荐')
    form.value = emptyForm()
    showForm.value = false
    loadLinks()
  } catch (e) {
    formError.value = e.message
  } finally {
    busy.value = false
  }
}

function openSkill(c) {
  uni.navigateTo({ url: `/pages/skills/detail?code=${encodeURIComponent(c)}&region=${region.value}` })
}


/** 測試入口：有可用題目時開放；需登錄（M3-2d 起跳作答頁）。 */
const tq = computed(() => quotaView(d.value && d.value.test))

/** 考試規則（限時、不能返回、哪些題不可用 AI）：改版時必須保留，開考前就能看到。 */
const examRules = computed(() => (d.value && d.value.test ? [d.value.test.note, d.value.test.ai_policy].filter(Boolean) : []))

/** M3-4：上次結果入口。 */
const lastText = computed(() => lastAttemptText(d.value && d.value.test && d.value.test.last_attempt))
function goLast() {
  const la = d.value && d.value.test && d.value.test.last_attempt
  if (la) uni.navigateTo({ url: resultPageUrl(la.id, code.value, region.value) })
}

/** M8-1：免費和兌換次數用完時，用積分換這項技能 1 次額外測試（二次確認）。 */
function exchange() {
  const cost = tq.value.exchange && tq.value.exchange.cost
  if (!cost) return
  uni.showModal({
    title: '兑换测试次数',
    content: `用 ${cost} 积分兑换「${(d.value && d.value.name) || code.value}」1 次额外测试？兑换后不退回。`,
    success: async (r) => {
      if (!r.confirm) return
      try {
        const out = await call('POST', 'me/points/exchange?script=hans', { skill_code: code.value })
        toast(`已兑换，剩余 ${out.balance} 积分`)
        load()
      } catch (e) {
        toast(e.message)
      }
    },
  })
}

const rc = computed(() => (d.value && d.value.my && d.value.my.recheck) || null)
const rcNote = ref('')
watch(rc, (x) => { rcNote.value = (x && x.note) || '' })
function goRecheck() {
  uni.navigateTo({ url: testPageUrl(code.value, region.value) + '&recheck=1' })
}
async function sendNote() {
  if (!rcNote.value.trim()) return uni.showToast({ title: '请先写说明', icon: 'none' })
  try {
    await call('POST', `me/rechecks/${rc.value.id}/note`, { text: rcNote.value.trim() })
    uni.showToast({ title: '已提交', icon: 'none' })
  } catch (e) { uni.showToast({ title: e.message, icon: 'none' }) }
}

function goTest() {
  if (!tq.value.canStart) return
  const url = testPageUrl(code.value, region.value)
  if (!requireLogin(url)) return
  uni.navigateTo({ url })
}

onLoad((q) => {
  code.value = (q && q.code) || ''
  region.value = q && q.region === 'hk' ? 'hk' : 'mainland'
})
onShow(load)
</script>

<style scoped>
.rck { border: 1px solid var(--line); background: var(--gold-soft); } .rck-t { font-weight: 700; color: var(--gold); } .rck-n { width: 100%; height: 72px; box-sizing: border-box; padding: 8px; border: 1px solid var(--line); border-radius: 8px; font-size: 14px; background: var(--panel); }
.faq-item { display: flex; flex-direction: column; gap: 3px; padding: 8px 0; border-bottom: 1px solid var(--line); }
.faq-q { font-size: 14px; font-weight: 600; color: var(--link); line-height: 1.5; }
.lk .sec { display: flex; flex-direction: column; gap: 8px; margin-top: 6px; }
.sec-t { font-size: 13px; font-weight: 600; color: var(--text); }
.lk-item { display: flex; flex-direction: column; gap: 3px; padding: 10px 0; border-bottom: 1px solid var(--line); }
.lk-item.sunk { opacity: 0.7; }
.lk-title { font-size: 15px; color: var(--link); font-weight: 500; line-height: 1.5; }
.lk-reason { font-size: 13px; line-height: 1.6; color: var(--text); }
.lk-act { display: flex; gap: 10px; align-items: center; margin-top: 2px; }
.vote { font-size: 13px; padding: 6px 12px; min-height: 20px; border: 1px solid var(--line); border-radius: 14px; color: var(--text); }
.vote.on { background: var(--gold); border-color: var(--gold); color: var(--ink); }
.rep { margin-left: auto; font-size: 12px; color: var(--mut); padding: 6px 0; }
.goal { gap: 8px; background: var(--tint); padding: 8px; border-radius: 8px; }
.btn-s { flex-shrink: 0; font-size: 13px; padding: 6px 14px; border-radius: 14px; background: var(--gold); color: var(--ink); }
.btn-s.off { background: var(--off); }
.btn-o { margin-top: 8px; min-height: 40px; border-radius: 10px; border: 1px solid var(--gold); color: var(--link); display: flex; align-items: center; justify-content: center; font-size: 14px; }
.form { display: flex; flex-direction: column; gap: 6px; margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--line); }
.ipt { border: 1px solid var(--line); border-radius: 8px; padding: 8px; font-size: 14px; min-height: 22px; background: var(--panel); }
.ipt.short { width: 90px; }
.ta { border: 1px solid var(--line); border-radius: 8px; padding: 8px; font-size: 14px; width: auto; height: 90px; }
.pick { font-size: 14px; color: var(--link); }
.err-t { font-size: 13px; color: var(--bad); }
.warn-t { font-size: 12px; color: var(--gold); }
.official-t { font-size: 12px; color: var(--link); }
.note.ai-ok { color: var(--ok); }
.note.link-t { color: var(--link); text-decoration: underline; }
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding-bottom: 32px; }
.head { padding: 16px; background: var(--panel); border-bottom: 1px solid var(--line); display: flex; flex-direction: column; gap: 4px; }
.h1 { font-size: 20px; font-weight: 700; }
.h2 { padding: 18px 16px 0; font-size: 16px; font-weight: 700; }
.soon { align-self: flex-start; font-size: 12px; color: var(--mut); border: 1px solid var(--line); border-radius: 10px; padding: 1px 8px; }
.card { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 6px; }
.card.err { color: var(--bad); }
.hint { margin: 24px 16px; color: var(--mut); font-size: 13px; }
.muted { font-size: 13px; color: var(--mut); }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.sub { margin-top: 6px; }
.li { font-size: 14px; line-height: 1.7; }
.row { display: flex; justify-content: space-between; align-items: center; }
.kv { display: flex; justify-content: space-between; gap: 12px; font-size: 14px; line-height: 1.6; }
.kv .muted { flex-shrink: 0; }
.ladder { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 4px; }
.stage { font-size: 12px; padding: 4px 8px; border-radius: 10px; background: var(--sunk); color: var(--mut); }
.stage.reached { background: var(--tint); color: var(--link); }
.stage.current { background: var(--gold); color: var(--ink); font-weight: 600; }
.bar-row { display: flex; flex-direction: column; gap: 4px; margin-top: 4px; }
.bar { height: 8px; border-radius: 4px; background: var(--sunk); overflow: hidden; }
.fill { height: 100%; background: var(--gold); border-radius: 4px; }
.quote { display: flex; flex-direction: column; gap: 4px; padding: 10px 0; border-bottom: 1px solid var(--line); }
.qtext { font-size: 13px; line-height: 1.7; color: var(--text); }
.qzh { font-size: 13px; line-height: 1.7; color: var(--link); }
.link { color: var(--link); font-size: 13px; min-height: 36px; display: flex; align-items: center; }
.note { display: block; margin: 6px 16px 0; font-size: 12px; color: var(--mut); text-align: center; }
.cta.off { background: var(--off); }
.xbtn { margin: 8px 16px 0; padding: 8px 0; border: 1px solid var(--gold); border-radius: 10px; color: var(--link); font-size: 13px; text-align: center; }
/* M18 關卡頁 */
.rule { font-size: 13px; line-height: 1.6; color: var(--mut); }
.lv { padding: 22px 16px 18px; display: flex; flex-direction: column; align-items: center; gap: 8px; background: radial-gradient(circle at 50% 20%, #2b3f7c, #0b1226 75%); } .li-big { width: 96px; height: 96px; } .lv .h1 { font-size: 25px; font-weight: 900; text-align: center; } .star { font-size: 24px; color: #3a4768; margin: 0 2px; } .star.on { color: var(--gold); } .lv .soon { align-self: center; }
.stepc { margin: 12px 16px 0; padding: 14px; border-radius: 20px; background: var(--panel); border: 2px solid var(--line); display: flex; flex-direction: column; gap: 10px; } .stepc.gold { border-color: var(--gold); } .stepc.ask { flex-direction: row; align-items: center; gap: 12px; }
.two { display: flex; gap: 10px; } .two .g-btn { flex: 1; padding: 6px 8px; }
.sh { display: flex; align-items: center; gap: 10px; } .si { width: 46px; height: 46px; } .st { flex: 1; font-size: 22px; font-weight: 900; } .pc { font-size: 13px; color: var(--mut); } .at { flex: 1; font-size: 16px; font-weight: 700; }
.vid { display: flex; align-items: center; gap: 12px; min-height: 48px; } .vp { color: var(--gold); font-size: 18px; } .vb { flex: 1; min-width: 0; display: flex; flex-direction: column; } .vt { font-size: 15px; font-weight: 600; line-height: 1.45; }
.stepc .note, .stepc .xbtn { margin-left: 0; margin-right: 0; } .more { margin: 16px; min-height: 44px; display: flex; align-items: center; justify-content: center; color: var(--link); font-size: 14px; }
</style>
