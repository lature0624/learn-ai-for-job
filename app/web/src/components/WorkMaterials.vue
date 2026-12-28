<!-- 作品評審材料（2026-12-02 M6-6）：題幹、簡報、成品清單（附考生對應文件）、過程要求、文件（圖片可點擊圈點，視頻按當前秒數圈點）、制作說明、鏈接、題內生成記錄。
     M11-7（b）（2026-12-07）現場題另顯示本次任務、挑戰碼、參數、讀數參考和元數據疑點。
     匿名：材料不含考生信息。markable 時點圖片觸發 mark 事件（file_id、相對坐標、視頻秒數）。 -->
<template>
  <view>
    <!-- M11-7（b）實物現場題：本次任務、挑戰碼、參數、讀數參考、元數據疑點（只給評審員） -->
    <view v-if="lv" class="card">
      <text class="h2">现场题 · 本次任务</text>
      <view v-if="lv.code" class="kv"><text>挑战码（视频开头和结尾应出示）</text><text class="code">{{ lv.code }}</text></view>
      <text class="stem pre">{{ lv.statement }}</text>
      <view v-for="p in lv.params" :key="'pa' + p.name" class="kv"><text>{{ p.name }}</text><text class="val">{{ p.value }}</text></view>
      <text v-if="lv.expect" class="small">{{ lv.expect }}</text>
      <template v-if="lv.flags.length">
        <text class="h3 warn">疑点（需核实）</text>
        <text v-for="(x, i) in lv.flags" :key="'lf' + i" class="li warn">· {{ x }}</text>
      </template>
    </view>
    <view class="card">
      <text class="h2">题目与简报</text>
      <text class="stem">{{ d.stem }}</text>
      <template v-if="d.brief">
        <view v-if="d.brief.brand" class="kv"><text>品牌与调性</text><text class="val">{{ d.brief.brand }}</text></view>
        <view v-if="d.brief.audience" class="kv"><text>目标人群</text><text class="val">{{ d.brief.audience }}</text></view>
        <view v-if="d.brief.goal" class="kv"><text>目标</text><text class="val">{{ d.brief.goal }}</text></view>
        <text v-if="(d.brief.must_have || []).length" class="li">必须有：{{ d.brief.must_have.join('；') }}</text>
        <text v-if="(d.brief.must_not || []).length" class="li">不能有：{{ d.brief.must_not.join('；') }}</text>
      </template>
    </view>
    <view class="card">
      <text class="h2">成品清单</text>
      <view v-for="x in deliv" :key="'dv' + x.no" class="sub">
        <text class="li">成品 {{ x.no }} · {{ x.name }}<text v-if="x.spec" class="small">（{{ x.spec }}）</text></text>
        <text class="small">{{ x.files.length ? '对应文件：' + x.files.map((f) => f.name).join('、') : '考生未对应文件' }}</text>
      </view>
      <template v-if="(d.process_required || []).length">
        <text class="h3">过程材料要求</text>
        <text v-for="(p, i) in d.process_required" :key="'p' + i" class="li">· {{ p }}</text>
      </template>
    </view>
    <view class="card">
      <text class="h2">交卷文件（{{ (d.files || []).length }}）</text>
      <text v-if="markable" class="small">点图片可圈出位置（视频先暂停再点「在此时间圈点」），圈点会附在评审里给考生参考。</text>
      <view v-for="f in d.files || []" :key="'f' + f.id" class="file">
        <text class="small">{{ f.role === 'final' ? '成品' : '过程' }} · {{ f.name }}</text>
        <view v-if="f.media === 'image' && f.url" :id="'img' + f.id" class="pic" @click="tapImage(f, $event)">
          <image class="img" :src="f.url" mode="widthFix" />
          <view v-for="m in marksOf(marks, f.id)" :key="'m' + m.idx" class="box" :style="markStyle(m)"><text class="tag">{{ m.idx }}</text></view>
        </view>
        <template v-else-if="f.media === 'video' && f.url">
          <video :id="'vid' + f.id" class="vid" :src="f.url" controls @timeupdate="onTime(f.id, $event)" />
          <view v-if="markable" class="link" @click="markVideo(f)">在此时间圈点（{{ (times[f.id] || 0).toFixed(1) }} 秒）</view>
          <text v-for="m in marksOf(marks, f.id)" :key="'vm' + m.idx" class="small">圈点 {{ m.idx }}：{{ m.t }} 秒</text>
        </template>
        <view v-else-if="f.url" class="link" @click="openUrl(f.url)">打开文件</view>
        <text v-else class="small">该类型文件不提供在线查看</text>
      </view>
    </view>
    <view v-if="d.draft && (d.draft.note || d.draft.record || (d.draft.links || []).length)" class="card">
      <text class="h2">{{ lv ? '考生填写的结果和说明' : '制作说明' }}</text>
      <text v-if="d.draft.note" class="stem">{{ d.draft.note }}</text>
      <text v-if="d.draft.record" class="stem">{{ d.draft.record }}</text>
      <text v-for="(l, i) in d.draft.links || []" :key="'l' + i" class="link" @click="openUrl(l)">{{ l }}</text>
    </view>
    <view v-if="(d.generations || []).length" class="card">
      <text class="h2">题内生成记录（{{ d.generations.length }}）</text>
      <text v-for="g in d.generations" :key="'g' + g.id" class="li">· {{ g.kind === 'video' ? '视频' : '图片' }}：{{ g.prompt }}</text>
    </view>
  </view>
</template>

<script setup>
import { openOut } from '../utils/net.js'
import { computed, reactive } from 'vue'
import { marksOf, markStyle, materialDeliv } from '../utils/review.js'
import { reviewerLiveView } from '../utils/livetask.js'
import { toRel } from '../utils/test.js'

const props = defineProps({ d: { type: Object, required: true }, marks: { type: Array, default: () => [] }, markable: Boolean })
const emit = defineEmits(['mark'])
const deliv = computed(() => materialDeliv(props.d))
const lv = computed(() => reviewerLiveView(props.d))
const times = reactive({})

/** 點圖片：換算為相對坐標後交給父頁面加圈點。 */
function tapImage(f, e) {
  if (!props.markable) return
  const pt = e && e.detail && typeof e.detail.x === 'number' ? e.detail : null
  uni.createSelectorQuery().select('#img' + f.id).boundingClientRect((rect) => {
    const rel = toRel(pt, rect)
    if (rel) emit('mark', { fileId: f.id, rel, t: null })
  }).exec()
}

/** 打開 PDF 或考生交的鏈接（只開 http／https，新窗口不帶來源）。 */
function openUrl(u) {
  const url = String(u || '')
  if (!/^(https?:\/\/|\/)/.test(url)) return
  if (typeof window !== 'undefined' && window.open) openOut(url)
  else uni.setClipboardData({ data: url })
}

function onTime(id, e) {
  times[id] = (e && e.detail && e.detail.currentTime) || 0
}

/** 視頻：在當前秒數圈點（位置取畫面中部）。 */
function markVideo(f) {
  emit('mark', { fileId: f.id, rel: { x: 0.5, y: 0.5 }, t: times[f.id] || 0 })
}
</script>

<style scoped>
.card { background: var(--panel); border-radius: 12px; padding: 14px 16px; margin: 10px 16px 0; display: flex; flex-direction: column; }
.h2 { font-size: 16px; font-weight: 600; margin-bottom: 6px; }
.h3 { font-size: 14px; font-weight: 600; margin-top: 8px; }
.pre { white-space: pre-wrap; word-break: break-word; }
.stem { font-size: 14px; line-height: 1.6; white-space: pre-wrap; }
.kv { display: flex; justify-content: space-between; font-size: 13px; margin-top: 4px; gap: 12px; }
.val { color: var(--text); text-align: right; flex: 1; }
.li { font-size: 13px; line-height: 1.6; color: var(--text); }
.small { font-size: 12px; color: var(--mut); line-height: 1.5; }
.sub { margin-top: 6px; display: flex; flex-direction: column; }
.file { margin-top: 10px; display: flex; flex-direction: column; }
.pic { position: relative; width: 100%; margin-top: 4px; line-height: 0; }
.img { width: 100%; }
.vid { width: 100%; height: 56vw; margin-top: 4px; }
.box { position: absolute; border: 2px solid #ff4d4f; border-radius: 4px; box-sizing: border-box; }
.tag { position: absolute; top: -2px; left: -2px; background: #ff4d4f; color: #fff; font-size: 11px; line-height: 16px; padding: 0 4px; }
.link { color: var(--link); font-size: 13px; margin-top: 4px; }
.code { font-size: 20px; font-weight: 800; letter-spacing: 4px; color: var(--link); font-family: monospace; }
.warn { color: var(--bad); }
</style>
