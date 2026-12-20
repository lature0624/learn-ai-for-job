<!-- M17-12b 端側 AI 部署的講評（2026-12-14）：自己的設定和參考設定並排，認錯的片子列出原因。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">设定对照</div>
    <div class="row hd"><span></span><b>你的</b><b>参考</b></div>
    <div v-for="r in m.rows" :key="r[0]" :class="['row', { no: r[1] !== r[2] }]"><span>{{ r[0] }}</span><b>{{ r[1] }}</b><b>{{ r[2] }}</b></div>
    <p>参考只是其中一种，漏报、误报都达标就行。</p>
    <template v-if="m.wrong.length">
      <div class="h">认错的片子</div>
      <div class="gd"><div v-for="x in m.wrong.slice(0, 8)" :key="x.i" class="one"><div class="ph"><i :style="photo(m.dev, x.i)"></i></div><b>{{ x.kind }} · {{ x.night ? '夜里' : '白天' }}</b><span v-if="x.why">{{ x.why }}</span></div></div>
      <p v-if="m.wrong.length > 8">另外还有 {{ m.wrong.length - 8 }} 段认错。</p>
    </template>
    <p v-if="m.ran">交付时把白天和夜里的漏报、误报分开写，并写明一共测了多少段，不要只写一个总的准确率。</p>
  </div>
</template>

<script setup>
import { photo } from '../utils/simEdge.js'

defineProps({ m: { type: Object, required: true } })
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 8px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; } .h { font-weight: 700; font-size: 15px; }
.row { display: grid; grid-template-columns: 76px 1fr 1fr; gap: 8px; padding: 8px; border-radius: 8px; background: #f1f3f6; font-size: 13px; line-height: 1.5; } .row span { color: #4a5059; } .row b { font-weight: 400; min-width: 0; } .row.hd { background: none; padding-bottom: 0; } .row.hd b { font-weight: 700; } .row.no b:nth-child(2) { color: #b4232a; font-weight: 700; }
.gd { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 10px; } .one { font-size: 13px; line-height: 1.5; } .one b { display: block; } .one span { color: #4a5059; } .ph { position: relative; aspect-ratio: 4 / 3; overflow: hidden; border-radius: 6px; } .ph i { position: absolute; inset: 0; background-repeat: no-repeat; }
p { margin: 0; font-size: 13px; line-height: 1.6; color: #4a5059; }
</style>
