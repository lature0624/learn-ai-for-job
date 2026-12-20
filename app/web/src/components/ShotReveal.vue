<!-- M17-12b AI 鏡頭驗收的講評（2026-12-13）：交卷後在時間軸上畫出每處瑕疵（綠＝找到，紅＝漏了）、自己的標記和截取範圍，附代表畫面。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div v-for="(m, i) in shots" :key="i" class="one">
      <div class="t">{{ shots.length > 1 ? `镜头 ${i + 1}：` : '' }}{{ m.name }}</div>
      <div class="bar">
        <div v-for="(f, k) in m.faults" :key="k" :class="['bx', { ok: f.found }]" :style="span(f.a, f.b, SHEET.frames)">{{ k + 1 }}</div>
        <div v-for="(p, k) in m.mine.marks" :key="`p${k}`" class="dot" :style="{ left: `${(p + 0.5) / SHEET.frames * 100}%` }"></div>
        <div v-if="m.mine.use === 'cut'" class="cut" :style="span(m.mine.in, m.mine.out + 1, SHEET.frames)"></div>
      </div>
      <div v-for="(f, k) in m.faults" :key="`t${k}`" class="row">
        <div class="pic" :style="frameStyle(m.src, SHEET, f.t)"></div>
        <div class="li"><b :class="{ ok: f.found }">{{ k + 1 }} {{ f.found ? '找到' : '漏了' }}</b> {{ sec(f.a, SHEET.fps) }}–{{ sec(f.b, SHEET.fps) }} 秒，{{ f.cat }}：{{ f.text }}</div>
      </div>
      <div class="li">{{ m.faults.length ? '' : '没有瑕疵。' }}{{ m.use === 'cut' ? '应该截取没有瑕疵的一段' : '没有一段够长，应该重做' }}（需要 {{ sec(m.need, SHEET.fps) }} 秒）。</div>
    </div>
    <div class="lg">色块是瑕疵出现的时间，白点是你的标记，蓝线是你截取的一段。</div>
  </div>
</template>

<script setup>
import { SHEET, frameStyle, sec, span } from '../utils/simShot.js'

defineProps({ shots: { type: Array, default: () => [] } })
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 18px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; }
.one { display: flex; flex-direction: column; gap: 8px; } .t { font-size: 14px; font-weight: 700; }
.bar { position: relative; height: 34px; border-radius: 6px; background: #e4e6ea; } .bx { position: absolute; top: 0; height: 26px; border-radius: 4px; background: #b3261e; color: #fff; font-size: 12px; font-weight: 700; display: flex; align-items: center; justify-content: center; } .bx.ok { background: #1e7a3c; }
.dot { position: absolute; top: 18px; width: 10px; height: 10px; margin-left: -5px; box-sizing: border-box; border-radius: 50%; background: #fff; border: 2px solid #1a1f26; } .cut { position: absolute; bottom: 0; height: 5px; border-radius: 3px; background: #2563eb; }
.row { display: flex; gap: 10px; align-items: center; } .pic { flex: none; width: 132px; aspect-ratio: 16 / 9; border-radius: 6px; background-repeat: no-repeat; background-color: #e6e6e6; }
.li, .lg { font-size: 13px; line-height: 1.6; color: #4a5059; } .li b { color: #b3261e; } .li b.ok { color: #1e7a3c; }
</style>
