<!-- M17-12b 一鍵成片把關的講評（2026-12-14）：有問題的和改過的逐處列出，配音可以點開再聽一遍對照。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">逐处对照</div>
    <div v-for="(r, i) in m.rows" :key="i" :class="['one', { bad: !r.ok }]">
      <b>{{ r.name }} · {{ r.what }}<em>{{ r.ok ? (r.mine ? '改对了' : '不用改') : '还有问题' }}</em></b>
      <div class="ln"><i>问题</i><span>{{ r.why }}</span></div>
      <div v-for="x in [['AI 出的', r.old], ['你的改法', r.mine], ['参考', r.ref]].filter((y) => y[1])" :key="x[0]" class="ln">
        <i>{{ x[0] }}</i><div v-if="x[1].img" class="mini"><StoryFrame :pic="x[1]" :cell="x[1].cell" /></div><span>{{ x[1].text }}</span>
        <div v-if="x[1].src" class="ear" @click="hear(x[1].src)">{{ now === x[1].src ? '停' : '听' }}</div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, ref } from 'vue'
import StoryFrame from './StoryFrame.vue'
import { dubPlayer } from '../utils/simDub.js'

defineProps({ m: { type: Object, required: true } })
const now = ref('')
const pl = dubPlayer()
async function hear(src) {
  if (now.value === src) { pl.stop(); now.value = ''; return }
  now.value = src
  if (await pl.play(src, 1, () => { now.value = '' }) === false) { now.value = ''; uni.showToast({ title: '声音没加载出来，请再点一次', icon: 'none' }) }
}
onBeforeUnmount(() => pl.close())
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; } .h { font-weight: 700; font-size: 15px; }
.one { padding: 10px 12px; border-radius: 10px; background: #eef8f1; display: flex; flex-direction: column; gap: 4px; } .one.bad { background: #fdf0f0; } .one > b { font-size: 14px; display: flex; justify-content: space-between; } .one em { font-style: normal; font-size: 13px; color: #1b7a43; } .one.bad em { color: #b4232a; }
.ln { display: flex; gap: 10px; align-items: center; font-size: 13px; line-height: 1.6; } .ln i { width: 56px; flex-shrink: 0; font-style: normal; color: #4a5059; } .ln span { flex: 1; min-width: 0; } .mini { width: 40px; flex-shrink: 0; }
.ear { width: 52px; min-height: 44px; flex-shrink: 0; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: #e3eefb; color: #0b4a86; font-size: 14px; cursor: pointer; }
</style>
