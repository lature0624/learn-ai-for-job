<!-- 每月挑戰詳情頁（2026-12-02 M8-6，PRD 4.7 F-COM）：說明、真實簡報（開始後才顯示）、參加（二次確認）→ 作品題作答頁；
     已參加顯示狀態，可繼續作答或看結果（沿用作品題頁面，帶 attempt 參數）。
     數據：/api/challenges/{id}、POST /api/challenges/{id}/join。 -->
<template>
  <view class="page">
    <text v-if="err" class="hint err">{{ err }}</text>
    <template v-if="c">
      <view class="card">
        <view class="row"><text class="title">{{ v.title }}</text><text :class="['tag', v.phase]">{{ v.phaseName }}</text></view>
        <text class="meta">{{ v.skill }} · {{ v.period }}</text>
        <text class="meta">{{ v.people }}</text>
        <text v-if="v.intro" class="ex">{{ v.intro }}</text>
      </view>

      <view v-if="b" class="card">
        <text class="sub">简报</text>
        <text class="ex">{{ b.stem }}</text>
        <text v-if="b.brand" class="small">品牌：{{ b.brand }}</text>
        <text v-if="b.audience" class="small">受众：{{ b.audience }}</text>
        <text v-if="b.goal" class="small">目标：{{ b.goal }}</text>
        <text v-if="(b.must_have || []).length" class="small">必须有：{{ b.must_have.join('、') }}</text>
        <text v-if="(b.must_not || []).length" class="small">不能有：{{ b.must_not.join('、') }}</text>
        <text v-for="(d, i) in b.deliverables" :key="i" class="small">成品 {{ i + 1 }}：{{ d.name }}（{{ d.media === 'video' ? '视频' : '图片' }}<text v-if="d.spec">，{{ d.spec }}</text>）</text>
        <text v-if="(b.process_required || []).length" class="small">过程文件：{{ b.process_required.join('、') }}</text>
      </view>
      <text v-else-if="v.phase === 'upcoming'" class="hint">挑战开始后公布简报。</text>

      <view class="card">
        <text v-if="v.stateName" class="small">我的状态：{{ v.stateName }}</text>
        <text v-if="v.deadline" class="small">{{ v.deadline }}</text>
        <text class="small">{{ CHALLENGE_REWARD }}</text>
        <text v-if="actErr" class="err-t">{{ actErr }}</text>
        <view v-if="action !== 'none'" :class="['btn', { off: busy }]" @click="go">{{ ACTION_LABEL[action] }}</view>
      </view>
    </template>
  </view>
</template>

<script setup>
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { ACTION_LABEL, CHALLENGE_REWARD, JOIN_CONFIRM, challengeAction, challengeItem, challengeTestUrl, challengeUrl } from '../../utils/challenge.js'

const id = ref(0)
const c = ref(null)
const err = ref('')
const actErr = ref('')
const busy = ref(false)

const v = computed(() => challengeItem(c.value))
const b = computed(() => c.value && c.value.brief)
const action = computed(() => challengeAction(c.value))

async function load() {
  try {
    c.value = (await call('GET', `challenges/${id.value}?script=hans`)).challenge
    err.value = ''
  } catch (e) {
    err.value = e.message
  }
}

function go() {
  if (busy.value) return
  if (action.value !== 'join') return uni.navigateTo({ url: challengeTestUrl(c.value) })
  if (!requireLogin(challengeUrl(id.value))) return
  uni.showModal({
    title: '参加挑战', content: JOIN_CONFIRM,
    success: async (m) => {
      if (!m.confirm) return
      busy.value = true
      actErr.value = ''
      try {
        c.value = (await call('POST', `challenges/${id.value}/join?script=hans`)).challenge
        uni.navigateTo({ url: challengeTestUrl(c.value) })
      } catch (e) {
        actErr.value = e.message
      } finally {
        busy.value = false
      }
    },
  })
}

onLoad((q) => { id.value = Number((q && q.id) || 0) })
onShow(() => { if (id.value) load() })
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding: 10px 0 32px; }
.card { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 6px; }
.row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.title { font-size: 16px; font-weight: 600; }
.sub { font-size: 14px; font-weight: 600; }
.tag { flex-shrink: 0; font-size: 11px; padding: 1px 6px; border-radius: 8px; background: var(--sunk); color: var(--mut); }
.tag.open { background: var(--ok-soft); color: var(--ok); }
.tag.upcoming { background: var(--gold-soft); color: var(--gold); }
.meta { font-size: 12px; color: var(--mut); line-height: 1.6; }
.ex { font-size: 13px; color: var(--text); line-height: 1.6; }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.hint { display: block; margin: 16px; color: var(--mut); font-size: 13px; text-align: center; }
.hint.err, .err-t { color: var(--bad); font-size: 13px; }
.btn { min-height: 44px; border-radius: 10px; background: var(--gold); color: var(--ink); display: flex; align-items: center; justify-content: center; font-size: 15px; }
.btn.off { background: var(--off); }
</style>
