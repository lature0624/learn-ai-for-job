<!-- M17-12b 電機調參的講評（2026-12-14）：自己的曲線和參考曲線疊在一起看。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">曲线对照</div>
    <div class="ps"><span>你的　P {{ m.mine.kp }}　I {{ m.mine.ki }}　D {{ m.mine.kd }}</span><span>参考　P {{ m.best.kp }}　I {{ m.best.ki }}　D {{ m.best.kd }}</span></div>
    <div v-for="r in m.runs" :key="r.name" class="one">
      <b>{{ r.name }}</b>
      <MotorCurve :targets="m.targets" :hold="m.hold" :sec="r.ref.length * m.step" :total="r.ref.length" :push="m.push" :lines="lines(r)" />
    </div>
    <p>能达标的参数不止一组，参考只是其中一种。</p>
  </div>
</template>

<script setup>
import MotorCurve from './MotorCurve.vue'

defineProps({ m: { type: Object, required: true } })
const lines = (r) => [{ pts: r.ref, color: '#5adc96', thin: true, name: '参考' }, ...(r.you.length ? [{ pts: r.you, color: '#38bdf8', name: '你的' }] : [])]
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; } .h { font-weight: 700; font-size: 15px; }
.ps { display: flex; flex-direction: column; font-size: 14px; line-height: 1.7; } .one b { display: block; margin-bottom: 6px; font-size: 14px; } p { margin: 0; font-size: 13px; line-height: 1.6; color: #4a5059; }
</style>
