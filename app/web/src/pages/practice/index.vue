<!-- 練習頁（2026-12-11 M13-2f；M13-2g（b）支持題內圖片）：技能詳情頁「练习」進入。無 qid 時列出該技能的練習題組；選一組作答，
     提交後即時判分，顯示逐題對錯、正確答案、解析與出處。練習不計入驗證、勳章、總榜，不佔每週測試次數；不需登錄。
     數據：/api/skills/{code}/practice、/api/practice/{qid}、/api/practice/{qid}/check（script=hans）。 -->
<template>
  <view class="page">
    <view v-if="error" class="card err">
      <text>{{ error }}</text>
      <view class="link" @click="reload">重试</view>
    </view>

    <!-- 題組列表 -->
    <template v-if="!q">
      <view v-if="loading" class="hint">加载中…</view>
      <view v-for="s in sets" :key="s.id" class="card set" @click="openSet(s.id)">
        <text class="h3">{{ s.title }}</text>
        <text class="small">共 {{ s.n_items }} 小题</text>
        <text v-if="s.source" class="small">{{ s.source }}</text>
      </view>
      <view v-if="!loading && !sets.length && !error" class="card"><text class="small">还没有练习题</text></view>
    </template>

    <!-- 作答 -->
    <template v-if="q">
      <view class="head">
        <text class="h1">{{ q.title }}</text>
        <CitedSource :a="q.attribution" />
        <text class="small">{{ stemText(q.stem) }}</text>
      </view>
      <view v-for="(it, i) in q.items" :key="i" class="card">
        <text class="qt">{{ i + 1 }}. [{{ TYPE_NAME[it.type] || '' }}] {{ it.q }}</text>
        <!-- 題內圖片：可放大；選項就是圖（图 1、图 2…）時點圖即選，交卷後才列出文字選項標答案（M16-3b，2026-12-13） -->
        <ChoiceImages v-if="it.images && it.images.length" light :images="it.images" :picked="answers[i]" :pickable="imgIsOption(it) && !rv" @pick="(j) => pick(i, it.type, j)" />
        <view v-for="(o, j) in imgIsOption(it) && !rv ? [] : it.options" :key="j"
              :class="['opt', { on: answers[i].includes(j), ok: rv && rv.items[i] && res.items[i].answer.includes(j) }]"
              @click="pick(i, it.type, j)">
          <text>{{ 'ABCDEF'[j] }}. {{ o }}</text>
        </view>
        <template v-if="rv">
          <text :class="['mark', rv.items[i].correct ? 'good' : 'bad']">{{ rv.items[i].mark }}</text>
          <text class="small">{{ rv.items[i].mine }} · {{ rv.items[i].answer }}</text>
          <text v-if="rv.items[i].explain" class="small">解析：{{ rv.items[i].explain }}</text>
        </template>
      </view>
      <view v-if="rv" class="card sum"><text class="h3">{{ rv.summary }}</text></view>
      <view v-if="!rv" :class="['cta', { off: busy }]" @click="submit">{{ busy ? '判分中…' : '提交' }}</view>
      <view v-else class="cta" @click="again">再做一次</view>
      <view v-if="sets.length > 1" class="xbtn" @click="backToList">换一组</view>
    </template>
  </view>
</template>

<script setup>
import { ref, computed } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { call } from '../../utils/session.js'
import { TYPE_NAME, emptyAnswers, imgIsOption, resultView, stemText, toggle, unanswered } from '../../utils/practice.js'
import ChoiceImages from '../../components/ChoiceImages.vue'
import CitedSource from '../../components/CitedSource.vue'

const code = ref('')
const sets = ref([])
const q = ref(null)
const answers = ref([])
const res = ref(null)
const error = ref('')
const loading = ref(false)
const busy = ref(false)
const rv = computed(() => resultView(res.value))

/** 讀題組列表。 */
async function loadSets() {
  loading.value = true
  try {
    sets.value = (await call('GET', `skills/${encodeURIComponent(code.value)}/practice?script=hans`)).items || []
    error.value = ''
  } catch (e) {
    error.value = '加载失败：' + e.message
  }
  loading.value = false
}

/** 打開一組題（作答視圖不含答案）。 */
async function openSet(id) {
  try {
    q.value = await call('GET', `practice/${id}?script=hans`)
    answers.value = emptyAnswers(q.value.items.length)
    res.value = null
    error.value = ''
  } catch (e) {
    error.value = '加载失败：' + e.message
  }
}

function pick(i, type, j) {
  if (res.value) return
  answers.value[i] = toggle(type, answers.value[i], j)
}

/** 提交判分；有未答小題時先確認。 */
async function submit() {
  if (busy.value) return
  const miss = unanswered(answers.value)
  if (miss.length) {
    const ok = await new Promise((r) => uni.showModal({ title: '还有未作答', content: `第 ${miss.join('、')} 题未作答，确定提交？`, success: (x) => r(x.confirm) }))
    if (!ok) return
  }
  busy.value = true
  try {
    res.value = await call('POST', `practice/${q.value.id}/check?script=hans`, { answers: answers.value })
  } catch (e) {
    uni.showToast({ title: e.message, icon: 'none' })
  }
  busy.value = false
}

function again() {
  answers.value = emptyAnswers(q.value.items.length)
  res.value = null
}

async function backToList() {
  q.value = null
  res.value = null
  if (!sets.value.length) await loadSets()
}

function reload() {
  error.value = ''
  if (q.value) openSet(q.value.id)
  else loadSets()
}

onLoad(async (o) => {
  code.value = (o && o.code) || ''
  const qid = o && o.qid
  if (qid) await openSet(qid)
  else await loadSets()
  if (!qid && sets.value.length === 1) await openSet(sets.value[0].id)
})
</script>

<style scoped>
.page { padding-bottom: 32px; background: var(--bg); color: var(--text); min-height: 100vh; }
@media (min-width: 800px) { .page { padding-left: calc(50% - 360px); padding-right: calc(50% - 360px); } }
.head { margin: 12px 16px 0; display: flex; flex-direction: column; gap: 4px; }
.h1 { font-size: 18px; font-weight: 600; }
.h3 { font-size: 15px; font-weight: 500; }
.hint { margin: 16px; color: var(--mut); font-size: 13px; }
.card { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 6px; }
.card.err { color: var(--bad); }
.card.sum { align-items: center; }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; overflow-wrap: anywhere; }
.qt { font-size: 14px; line-height: 1.6; }
.opt { padding: 10px 12px; border: 1px solid var(--line); border-radius: 10px; font-size: 14px; }
.opt.on { border-color: var(--gold); background: var(--tint); }
.opt.ok { border-color: var(--ok); background: var(--ok-soft); }
.mark { font-size: 13px; font-weight: 500; }
.mark.good { color: var(--ok); }
.mark.bad { color: var(--bad); }
.link { color: var(--link); font-size: 13px; }
.cta { margin: 16px 16px 0; min-height: 48px; border-radius: 12px; background: var(--gold); color: var(--ink); display: flex; align-items: center; justify-content: center; font-size: 15px; font-weight: 500; }
.cta.off { background: var(--off); }
.xbtn { margin: 8px 16px 0; padding: 8px 0; border: 1px solid var(--gold); border-radius: 10px; color: var(--link); font-size: 13px; text-align: center; }
</style>
