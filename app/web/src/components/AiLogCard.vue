<!-- M11-3 AI 協作記錄卡片（2026-12-06）：作答結果頁下方，可選填用了哪些 AI 工具、幾輪對話、人工修正了哪裡、
     對話原文（≤20000 字）和最多 3 張截圖。作答中或交卷後 24 小時內可改；刪除隨時可以。
     過程證據，不影響分數；工具／輪數／人工修正顯示在技能卡「AI 協作方式」，原文和截圖只本人可見。 -->
<template>
  <view v-if="d" class="card">
    <text class="h2">AI 协作记录（选填）</text>
    <text class="small">{{ d.note }}</text>
    <template v-if="d.editable">
      <text class="lbl">用了哪些 AI 工具（用顿号或逗号分隔，最多 {{ L.tools }} 个）</text>
      <input v-model="f.tools" class="in" maxlength="120" placeholder="如：DeepSeek、豆包" />
      <text class="lbl">大约对话了几轮（可不填）</text>
      <input v-model="f.rounds" class="in" type="number" maxlength="3" placeholder="如：6" />
      <text class="lbl">人工修正了哪里（AI 哪里不对、你怎么判断和改的；最多 {{ L.fix }} 字）</text>
      <textarea v-model="f.humanFix" class="ta" :maxlength="L.fix" auto-height placeholder="如：AI 没看出右上角对齐问题，我对照规范补上" />
      <text class="lbl">对话记录原文（可只贴关键几轮，只有你自己能看到）</text>
      <textarea v-model="f.logText" class="ta" :maxlength="L.text" placeholder="粘贴与 AI 的对话" />
      <view class="shots">
        <view v-for="s in shots" :key="s.n" class="shot">
          <image class="thumb" :src="s.url" mode="aspectFill" @click="preview(s)" />
          <text class="del" @click="delShot(s.n)">删除</text>
        </view>
        <view v-if="d.log && shots.length < L.shots" :class="['add', { off: busy }]" @click="pickShot">＋截图</view>
      </view>
      <text v-if="!d.log" class="small">保存后可再加最多 {{ L.shots }} 张对话截图（请先遮挡手机号等个人信息）。</text>
      <text v-if="err" class="small err-t">{{ err }}</text>
      <view :class="['btn', 'ghost', 'sm', { off: busy }]" @click="save">{{ d.log ? '更新记录' : '保存记录' }}</view>
      <text v-if="d.log" class="link" @click="removeAll">删除整份记录</text>
    </template>
    <template v-else-if="d.log">
      <text class="small">工具：{{ (d.log.tools || []).join('、') || '未填写' }}<text v-if="d.log.rounds !== null"> · {{ d.log.rounds }} 轮</text></text>
      <text v-if="d.log.human_fix" class="small">人工修正：{{ d.log.human_fix }}</text>
      <text v-if="d.log.log_text" class="small">对话记录 {{ d.log.log_text.length }} 字（仅自己可见）</text>
      <view v-if="shots.length" class="shots">
        <image v-for="s in shots" :key="s.n" class="thumb" :src="s.url" mode="aspectFill" @click="preview(s)" />
      </view>
      <text class="small">已超过 {{ L.hours }} 小时，不能再修改，可以删除。</text>
      <text class="link" @click="removeAll">删除整份记录</text>
    </template>
    <text v-else class="small">已超过填写时间（交卷后 {{ L.hours }} 小时内可填）。</text>
  </view>
</template>

<script setup>
import { absData, apiUrl } from '../utils/net.js'
import { computed, ref, watch } from 'vue'
import { call, session } from '../utils/session.js'
import { AL_LIMITS, AL_SHOT_EXT, formFromLog, precheckAiShot, validateAiLog } from '../utils/ailog.js'

const props = defineProps({ attemptId: { type: Number, required: true } })
const d = ref(null)
const f = ref(formFromLog(null))
const err = ref('')
const busy = ref(false)
const L = computed(() => ({ ...AL_LIMITS, ...((d.value && d.value.limits) || {}) }))
const shots = computed(() => (d.value && d.value.log && d.value.log.shots) || [])
const base = () => `test/attempts/${props.attemptId}/ai-log`

function setData(x) {
  d.value = x
  f.value = formFromLog(x.log)
}

async function load() {
  try { setData(await call('GET', `${base()}?script=hans`)) } catch (e) { err.value = e.message }
}
watch(() => props.attemptId, load, { immediate: true })

async function save() {
  if (busy.value) return
  const v = validateAiLog(f.value)
  if (!v.ok) { err.value = v.error; return }
  err.value = ''
  busy.value = true
  try {
    setData(await call('PUT', `${base()}?script=hans`, v.body))
    uni.showToast({ title: '已保存', icon: 'none' })
  } catch (e) { err.value = e.message } finally { busy.value = false }
}

function pickShot() {
  if (busy.value) return
  uni.chooseImage({
    count: 1, extension: AL_SHOT_EXT,
    success: (res) => {
      const file = res.tempFiles && res.tempFiles[0]
      const chk = precheckAiShot(file, shots.value.length)
      if (!chk.ok) { err.value = chk.msg; return }
      upload(file, (file && file.path) || res.tempFilePaths[0])
    },
  })
}

/** 上傳 1 張截圖（H5 的 uploadFile 需同時傳 file 和 filePath）。 */
function upload(file, path) {
  const s = session()
  busy.value = true
  err.value = ''
  uni.uploadFile({
    url: apiUrl(`/api/${base()}/shots?script=hans`), file, filePath: path, name: 'file',
    header: s ? { Authorization: `Bearer ${s.token}` } : {},
    success: (r) => {
      let x = null
      try { x = absData(typeof r.data === 'string' ? JSON.parse(r.data) : r.data) } catch (e) { x = null }
      if (r.statusCode >= 200 && r.statusCode < 300 && x) setData(x)
      else {
        const det = x && x.detail
        err.value = (det && (det.msg || det)) || (r.statusCode === 413 ? '截图太大' : `截图上传失败（${r.statusCode}）`)
      }
    },
    fail: () => { err.value = '截图上传失败，请检查网络' },
    complete: () => { busy.value = false },
  })
}

async function delShot(n) {
  if (busy.value) return
  busy.value = true
  try { setData(await call('DELETE', `${base()}/shots/${n}?script=hans`)) } catch (e) { err.value = e.message } finally { busy.value = false }
}

function removeAll() {
  if (busy.value) return
  uni.showModal({
    title: '删除 AI 协作记录', content: '删除后技能卡上的这条「AI 协作方式」也会去掉，确定吗？',
    success: async (r) => {
      if (!r.confirm) return
      busy.value = true
      try { setData(await call('DELETE', `${base()}?script=hans`)) } catch (e) { err.value = e.message } finally { busy.value = false }
    },
  })
}

function preview(s) {
  uni.previewImage({ urls: shots.value.map((x) => x.url), current: s.url })
}
</script>

<style scoped>
.card { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 6px; }
.h2 { font-size: 15px; font-weight: 700; }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.lbl { font-size: 13px; color: var(--text); margin-top: 4px; }
.in { border: 1px solid var(--line); border-radius: 8px; padding: 6px 8px; font-size: 14px; background: var(--panel); }
.ta { width: 100%; min-height: 84px; box-sizing: border-box; padding: 8px; border: 1px solid var(--line); border-radius: 8px; font-size: 14px; background: var(--panel); }
.shots { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 4px; }
.shot { display: flex; flex-direction: column; align-items: center; gap: 2px; }
.thumb { width: 80px; height: 80px; border-radius: 6px; background: var(--sunk); }
.add { width: 80px; height: 80px; border: 1px dashed var(--line); border-radius: 6px; display: flex; align-items: center; justify-content: center; font-size: 13px; color: var(--link); }
.del { font-size: 12px; color: var(--bad); }
.err-t { color: var(--bad); }
.btn { width: 100%; text-align: center; padding: 8px 0; border-radius: 22px; font-size: 14px; box-sizing: border-box; margin-top: 4px; }
.btn.ghost { border: 1px solid var(--gold); color: var(--link); background: var(--panel); }
.btn.off, .add.off { opacity: 0.5; }
.link { font-size: 13px; color: var(--link); text-align: center; }
</style>
