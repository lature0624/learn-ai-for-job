<!-- M17-12b 零件檢測台的講評（2026-12-14）：自己的設定和參考設定並排，判錯的零件列出卡尺、天平和機器的讀數。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">设定对照</div>
    <div class="row hd"><span></span><b>你的</b><b>参考</b></div>
    <div v-for="r in m.rows" :key="r[0]" :class="['row', { no: r[1] !== r[2] }]"><span>{{ r[0] }}</span><b>{{ r[1] }}</b><b>{{ r[2] }}</b></div>
    <p>参考只是其中一种，结果达标就行。<template v-if="m.per">这台设备的震动每 {{ m.per }} 个读数来回一次，平均的个数取它的整数倍，震动正好抵消。</template></p>
    <template v-if="m.wrong.length">
      <div class="h">判错的零件</div>
      <div v-for="x in m.wrong.slice(0, 6)" :key="x.n" class="one"><div class="ph"><PartPic v-if="text" :size="SIZE" :px="photoOf(text, x.i, SIZE)" /></div><div><b>{{ x.n }} 号 · {{ x.kind }}</b><span>{{ x.why }}</span></div></div>
      <p v-if="m.wrong.length > 6">另外还有 {{ m.wrong.length - 6 }} 个判错。</p>
    </template>
    <p>交付时把漏掉的不良和误判的良品分开写，并写明一共测了多少个，不要只写一个总的准确率。</p>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import PartPic from './PartPic.vue'
import { call } from '../utils/session.js'
import { photoOf } from '../utils/simGauge.js'

const props = defineProps({ m: { type: Object, required: true } })
const SIZE = [96, 80]
const text = ref('')
onMounted(async () => { if (props.m.wrong.length) try { text.value = (await call('GET', `sim/gauge/${props.m.dev}/${props.m.light}.json`)).px } catch { /* 沒有照片也能看文字 */ } })
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 8px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; } .h { font-weight: 700; font-size: 15px; }
.row { display: grid; grid-template-columns: 64px 1fr 1fr; gap: 8px; padding: 8px; border-radius: 8px; background: #f1f3f6; font-size: 13px; line-height: 1.5; } .row span { color: #4a5059; } .row b { font-weight: 400; min-width: 0; } .row.hd { background: none; padding-bottom: 0; } .row.hd b { font-weight: 700; } .row.no b:nth-child(2) { color: #b4232a; font-weight: 700; }
.one { display: grid; grid-template-columns: 84px minmax(0, 1fr); gap: 10px; font-size: 13px; line-height: 1.5; } .one b { display: block; } .one span { color: #4a5059; } .ph { min-height: 70px; }
p { margin: 0; font-size: 13px; line-height: 1.6; color: #4a5059; }
</style>
