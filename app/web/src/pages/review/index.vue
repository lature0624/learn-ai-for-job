<!-- 評審資格與任務（2026-12-02 M6-6，PRD F-REV-1／2／7）：我的 → 评审资格。
     逐技能顯示階段、授權狀態、過渡期／正式期，可申請、進入校準考核；下方為評審任務列表（匿名，待評在前）。 -->
<template>
  <view class="wrap">
    <view v-if="err" class="card"><text class="small err">{{ err }}</text></view>
    <view class="card">
      <text class="h2">我的评审资格</text>
      <text v-if="loaded && !rows.length" class="small pad">🔒 任一技能到「平台初评」解锁</text>
      <view v-for="r in rows" :key="r.code" class="sub row-card">
        <view class="kv"><text class="li b">{{ r.name }}</text><text class="tagx">{{ r.status }}</text></view>
        <text class="small">我的状态：{{ r.stage }}</text>
        <text class="small">{{ r.hint }}</text>
        <view v-if="r.action === 'apply'" :class="['btn', { off: busy }]" @click="apply(r)">申请成为评审员</view>
        <view v-else-if="r.action === 'calib'" class="btn" @click="goCalib(r)">去校准考核</view>
      </view>
    </view>
    <view class="card">
      <text class="h2">评审任务</text>
      <text class="small">双方匿名 · 每单限 {{ assignHours }} 小时，超时收回</text>
      <text v-if="loaded && !todo.length && !done.length" class="small pad">暂无评审任务。</text>
      <view v-for="t in todo" :key="'t' + t.id" class="sub row-card" @click="goTask(t)">
        <view class="kv"><text class="li b">{{ t.skill }}</text><text :class="['tagx', { warn: t.urgent }]">{{ t.status }}</text></view>
        <text :class="['small', { warnt: t.urgent }]">{{ t.when }}</text>
      </view>
      <template v-if="done.length">
        <text class="h3">已结束</text>
        <view v-for="t in done" :key="'d' + t.id" class="sub row-card" @click="t.code === 'submitted' && goTask(t)">
          <view class="kv"><text class="li">{{ t.skill }}</text><text class="tagx gray">{{ t.status }}</text></view>
          <text class="small">{{ t.when }}</text>
        </view>
      </template>
    </view>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { grantRow, taskRow } from '../../utils/review.js'

const rows = ref([])
const todo = ref([])
const done = ref([])
const assignHours = ref(24)
const loaded = ref(false)
const busy = ref(false)
const err = ref('')

/** 進入頁面刷新資格和任務。 */
onShow(async () => {
  if (!requireLogin('/pages/review/index')) return
  await load()
})

async function load() {
  err.value = ''
  try {
    const [rv, tk] = await Promise.all([call('GET', 'me/reviewer?script=hans'), call('GET', 'me/review-tasks?script=hans')])
    rows.value = rv.items.map(grantRow)
    todo.value = tk.todo.map(taskRow)
    done.value = tk.done.map(taskRow)
    assignHours.value = tk.assign_hours || 24
  } catch (e) {
    err.value = e.message
  }
  loaded.value = true
}

/** 申請評審資格 → 待校準。 */
async function apply(r) {
  if (busy.value) return
  busy.value = true
  try {
    await call('POST', `me/reviewer/${encodeURIComponent(r.code)}/apply?script=hans`)
    uni.showToast({ title: '已申请，请完成校准考核', icon: 'none' })
    await load()
  } catch (e) {
    uni.showToast({ title: e.message, icon: 'none' })
  }
  busy.value = false
}

function goCalib(r) {
  uni.navigateTo({ url: `/pages/review/calib?skill=${encodeURIComponent(r.code)}&name=${encodeURIComponent(r.name)}` })
}

function goTask(t) {
  uni.navigateTo({ url: `/pages/review/task?id=${t.id}` })
}
</script>

<style scoped>
.wrap { padding-bottom: 32px; }
.card { background: var(--panel); border-radius: 12px; padding: 14px 16px; margin: 10px 16px 0; display: flex; flex-direction: column; }
.h2 { font-size: 16px; font-weight: 600; margin-bottom: 6px; }
.h3 { font-size: 14px; font-weight: 600; margin-top: 12px; }
.li { font-size: 14px; color: var(--text); }
.b { font-weight: 600; }
.small { font-size: 12px; color: var(--mut); line-height: 1.5; }
.pad { margin-top: 10px; }
.err { color: var(--bad); }
.sub { margin-top: 10px; display: flex; flex-direction: column; }
.row-card { border-top: 1px solid var(--line); padding-top: 10px; }
.kv { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.tagx { font-size: 12px; padding: 2px 8px; border-radius: 10px; background: var(--tint); color: var(--link); }
.tagx.warn { background: #4a2430; color: var(--bad); }
.tagx.gray { background: var(--sunk); color: var(--mut); }
.warnt { color: var(--bad); }
.btn { margin-top: 8px; height: 36px; line-height: 36px; text-align: center; border-radius: 18px; background: var(--gold); color: var(--ink); font-size: 14px; }
.btn.off { opacity: 0.5; }
</style>
