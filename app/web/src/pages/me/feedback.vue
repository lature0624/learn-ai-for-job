<!-- 意見反饋頁（2026-12-05 M10-8）：內測用戶提交問題／建議（文字＋可選 1 張截圖），查看自己最近反饋的處理狀態。
     先提交文字得到反饋 id，再補傳截圖（後端重新編碼去掉定位等信息）；截圖失敗不影響文字已收到。 -->
<template>
  <view class="wrap">
    <view class="card">
      <text class="h2">意见反馈</text>
      <text class="desc">{{ notice }}</text>
      <view class="cats">
        <view v-for="c in cats" :key="c.code" :class="['cat', { on: form.category === c.code }]" @click="form.category = c.code">{{ c.name }}</view>
      </view>
      <textarea class="ta" v-model="form.body" :maxlength="limits.bodyMax" placeholder="在哪个页面、做了什么、看到了什么／希望怎样改进" />
      <text class="muted">{{ bodyLen }}/{{ limits.bodyMax }}</text>
      <view class="shot">
        <view v-if="shot" class="row">
          <text class="desc">已选截图：{{ shot.name || '图片' }}</text>
          <text class="link" @click="shot = null">移除</text>
        </view>
        <text v-else class="link" @click="pickShot">＋ 添加截图（可选，1 张）</text>
      </view>
      <view v-if="err" class="err">{{ err }}</view>
      <view v-if="ok" class="okmsg">{{ ok }}</view>
      <view :class="['btn', { dis: busy }]" @click="submit">{{ busy ? '提交中…' : '提交反馈' }}</view>
    </view>

    <view class="card" v-if="items.length">
      <text class="h2">我的反馈</text>
      <view v-for="x in items" :key="x.id" class="item">
        <view class="row">
          <text class="tag">{{ x.category_name }}</text>
          <text :class="['st', { done: x.status === 'done' }]">{{ x.status_name }}</text>
        </view>
        <text class="body">{{ x.body }}</text>
        <text class="muted">{{ fmt(x.created_at) }}{{ x.has_shot ? ' · 含截图' : '' }}</text>
      </view>
    </view>
  </view>
</template>

<script setup>
import { apiUrl } from '../../utils/net.js'
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { call, requireLogin, session } from '../../utils/session.js'
import { FB_CATEGORIES, FB_LIMITS, FB_NOTICE, FB_SHOT_EXT, fromPage, precheckShot, validateFeedback } from '../../utils/feedback.js'

const cats = FB_CATEGORIES
const limits = FB_LIMITS
const notice = FB_NOTICE
const form = ref({ category: 'bug', body: '', page: '' })
const shot = ref(null)
const busy = ref(false)
const err = ref('')
const ok = ref('')
const items = ref([])
const bodyLen = computed(() => Array.from(form.value.body || '').length)

onLoad((q) => { form.value.page = fromPage(q) })

/** 進入頁面：未登錄跳登錄；已登錄拉本人最近反饋。 */
onShow(async () => {
  if (!requireLogin('/pages/me/feedback')) return
  await loadMine()
})

async function loadMine() {
  try {
    items.value = (await call('GET', 'feedback/mine?script=hans')).items
  } catch (e) {
    items.value = []
  }
}

const fmt = (v) => (v ? new Date(v).toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' }) : '')

/** 選 1 張截圖（只預檢，提交時再上傳）。 */
function pickShot() {
  uni.chooseImage({
    count: 1, extension: FB_SHOT_EXT,
    success: (res) => {
      const f = res.tempFiles && res.tempFiles[0]
      const chk = precheckShot(f)
      if (!chk.ok) return (err.value = chk.msg)
      err.value = ''
      shot.value = { file: f, path: f.path || res.tempFilePaths[0], name: f.name || '' }
    },
  })
}

/** 上傳截圖到已建好的反饋；返回錯誤文案（成功返回 ''）。 */
function uploadShot(fid) {
  const s = session()
  return new Promise((resolve) => {
    uni.uploadFile({
      // H5 的 uploadFile 需同時傳 file 和 filePath
      url: apiUrl(`/api/feedback/${fid}/shot?script=hans`), file: shot.value.file, filePath: shot.value.path, name: 'file',
      header: s ? { Authorization: `Bearer ${s.token}` } : {},
      success: (r) => {
        if (r.statusCode >= 200 && r.statusCode < 300) return resolve('')
        let d = null
        try { d = typeof r.data === 'string' ? JSON.parse(r.data) : r.data } catch (e) { d = null }
        const det = d && d.detail
        resolve((det && (det.msg || det)) || (r.statusCode === 413 ? '截图太大' : `截图上传失败（${r.statusCode}）`))
      },
      fail: () => resolve('截图上传失败，请检查网络'),
    })
  })
}

async function submit() {
  if (busy.value) return
  ok.value = ''
  const chk = validateFeedback(form.value)
  if (!chk.ok) return (err.value = chk.error)
  err.value = ''
  busy.value = true
  try {
    const r = await call('POST', 'feedback?script=hans', chk.body)
    let msg = '已收到，谢谢你的反馈！'
    if (shot.value) {
      const e = await uploadShot(r.id)
      if (e) msg = `文字反馈已收到，但截图未上传：${e}`
    }
    ok.value = msg
    form.value = { ...form.value, body: '' }
    shot.value = null
    await loadMine()
  } catch (e) {
    err.value = e.message
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.wrap { padding: 32rpx; display: flex; flex-direction: column; gap: 24rpx; }
.card { background: var(--panel); border-radius: 20rpx; padding: 32rpx; display: flex; flex-direction: column; gap: 16rpx; }
.h2 { font-size: 32rpx; font-weight: 600; }
.desc { font-size: 26rpx; color: var(--mut); }
.muted { font-size: 24rpx; color: var(--mut); }
.cats { display: flex; gap: 16rpx; }
.cat { padding: 10rpx 28rpx; border-radius: 30rpx; border: 1px solid var(--line); font-size: 26rpx; color: var(--mut); }
.cat.on { border-color: var(--gold); color: var(--link); background: var(--tint); }
.ta { width: auto; min-height: 240rpx; border: 1px solid var(--line); border-radius: 12rpx; padding: 16rpx; font-size: 28rpx; }
.link { color: var(--link); font-size: 28rpx; }
.row { display: flex; justify-content: space-between; align-items: center; }
.err { color: var(--bad); font-size: 26rpx; }
.okmsg { color: var(--ok); font-size: 26rpx; }
.btn { height: 84rpx; line-height: 84rpx; text-align: center; border-radius: 42rpx; background: var(--gold); color: var(--ink); font-size: 30rpx; }
.btn.dis { opacity: 0.6; }
.item { padding: 16rpx 0; border-bottom: 1px solid var(--line); display: flex; flex-direction: column; gap: 8rpx; }
.tag { font-size: 24rpx; color: var(--mut); }
.st { font-size: 24rpx; color: var(--gold); }
.st.done { color: var(--ok); }
.body { font-size: 28rpx; white-space: pre-wrap; word-break: break-all; }
</style>
