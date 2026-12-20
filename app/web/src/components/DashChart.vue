<!-- M17-9③ 看板卡片的圖（F0-4，2026-12-19）：折線、柱形、餅圖或一個大數字；mini 用於看板縮略圖。文字用 HTML 疊放，字號不隨寬度縮小。 -->
<template>
  <div v-if="card.kpi" :class="['kpi', { mini }]" data-op="kpi"><b>{{ numText(a.val) }}</b><span>{{ card.unit }}</span></div>
  <div v-else :class="['dc', { mini }]" :data-type="g.type">
    <div v-if="!mini && card.titles" class="tt">{{ card.titles[a.title] }}</div>
    <div v-if="!mini" class="un">单位：{{ a.unit }}</div>
    <div v-if="g.type === 'pie'" class="pie">
      <svg viewBox="0 0 100 100"><path v-for="(s, i) in g.slices" :key="i" :d="s.d" :fill="s.color" stroke="#fff" stroke-width="1.5" /></svg>
      <div v-if="!mini" class="lg"><div v-for="s in g.slices" :key="s.label"><i :style="{ background: s.color }" />{{ s.label }}　<b>{{ s.text }}</b>{{ s.part ? ' *' : '' }}</div></div>
    </div>
    <template v-else>
      <div class="plot">
        <template v-if="!mini"><span class="ax" style="top: 0">{{ numText(g.hi) }}</span><span class="ax" style="bottom: 0" data-op="lo">{{ numText(g.lo) }}</span></template>
        <div class="in">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none">
            <line v-for="y in [0, 50]" :key="y" x1="0" x2="100" :y1="y" :y2="y" stroke="#e6e6e6" stroke-width="1" vector-effect="non-scaling-stroke" />
            <template v-if="g.type === 'line'"><path :d="g.line" fill="none" stroke="#257de0" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke" /><path v-if="g.dash" :d="g.dash" fill="none" stroke="#257de0" stroke-width="2" stroke-dasharray="4 4" vector-effect="non-scaling-stroke" /></template>
            <line x1="0" x2="100" y1="100" y2="100" stroke="#9a9a9a" stroke-width="1" vector-effect="non-scaling-stroke" />
          </svg>
          <template v-for="p in g.marks" :key="p.label">
            <div v-if="g.type === 'bar'" :class="['bar', { part: p.part }]" :style="{ left: `${p.x - p.w / 2}%`, width: `${p.w}%`, height: `${p.h}%` }" />
            <div v-else :class="['dot', { part: p.part }]" :style="{ left: `${p.x}%`, top: `${p.y}%` }" />
            <span v-if="!mini" class="vl" :style="{ left: `${p.x}%`, ...(p.below ? { top: `${p.y}%`, marginTop: '6px' } : { bottom: `${p.h}%` }) }">{{ p.text }}</span>
          </template>
        </div>
      </div>
      <div v-if="!mini" class="xs"><span v-for="p in g.marks" :key="p.label">{{ p.label }}{{ p.part ? ' *' : '' }}</span></div>
    </template>
    <div v-if="!mini && card.part && a.tail === 'mark'" class="un">* {{ card.part }}</div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { chart, numText } from '../utils/simDash.js'

const props = defineProps({ card: { type: Object, required: true }, a: { type: Object, required: true }, mini: { type: Boolean, default: false } })
const g = computed(() => (props.card.kpi ? null : chart(props.card, props.a)))
</script>

<style scoped>
.kpi { display: flex; align-items: baseline; gap: 6px; color: #191919; padding: 12px 0; } .kpi b { font-size: 40px; line-height: 1.1; } .kpi.mini { padding: 0; height: 64px; align-items: center; } .kpi.mini b { font-size: 26px; } .kpi span { color: #666; font-size: 14px; }
.dc { color: #191919; min-width: 0; } .tt { font-weight: 700; font-size: 15px; line-height: 1.5; overflow-wrap: anywhere; } .un { font-size: 12px; line-height: 1.8; color: #666; }
.plot { position: relative; height: 190px; padding: 20px 0 0 52px; box-sizing: border-box; } .in { position: relative; height: 100%; } svg { position: absolute; inset: 0; width: 100%; height: 100%; display: block; overflow: visible; }
.ax { position: absolute; left: 0; width: 46px; text-align: right; font-size: 11px; line-height: 14px; color: #666; } .ax[style*="top"] { margin-top: 13px; }
.bar { position: absolute; bottom: 0; background: #257de0; border-radius: 4px 4px 0 0; box-sizing: border-box; } .bar.part { background: #e4effc; border: 2px dashed #257de0; border-bottom: 0; }
.dot { position: absolute; width: 9px; height: 9px; margin: -6.5px 0 0 -6.5px; border-radius: 50%; background: #257de0; border: 2px solid #fff; } .dot.part { background: #fff; border-color: #257de0; }
.vl { position: absolute; transform: translateX(-50%); margin-bottom: 5px; font-size: 11px; line-height: 14px; white-space: nowrap; text-shadow: 0 0 3px #fff, 0 0 3px #fff, 0 0 3px #fff; }
.xs { display: flex; padding-left: 52px; margin-top: 4px; } .xs span { flex: 1; min-width: 0; text-align: center; font-size: 11px; line-height: 1.35; color: #666; }
.pie { display: flex; align-items: center; gap: 14px; padding: 8px 0; } .pie svg { position: static; flex: none; width: 130px; height: 130px; } .lg { font-size: 12px; line-height: 1.9; min-width: 0; } .lg i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; }
.mini .plot { height: 64px; padding: 6px 0 0; } .mini .pie { padding: 0; height: 64px; justify-content: center; } .mini .pie svg { width: 60px; height: 60px; } .mini .bar.part { border-width: 1px; } .mini .dot { width: 5px; height: 5px; margin: -4.5px 0 0 -4.5px; }
</style>
