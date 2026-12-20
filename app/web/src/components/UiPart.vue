<!-- M17-11③ 模擬手機界面上的一處元素（G0-4，2026-12-20）：按設定即時畫出來；view＝big 時字號加倍，view＝tap 時框出點擊區。作答頁和講評共用。 -->
<template>
  <div :class="['pt', `v-${view}`]" :data-kind="p.kind" :style="{ '--k': view === 'big' ? 2 : 1 }">
    <div v-if="p.kind === 'title'" class="t24" :style="{ color: a.fg }">{{ p.text }}</div>
    <div v-else-if="p.kind === 'note'" class="t14" :style="{ color: a.fg }">{{ p.text }}</div>
    <div v-else-if="p.kind === 'hero'" class="hero" :style="{ backgroundImage: `linear-gradient(rgba(0,0,0,${a.shade / 100}), rgba(0,0,0,${a.shade / 100})), linear-gradient(90deg, ${p.photo[0]}, ${p.photo[1]})` }">
      <svg class="hill" viewBox="0 0 100 40" preserveAspectRatio="none"><path d="M0 40L22 14L40 32L63 8L100 36V40Z" :fill="p.photo[0]" :opacity="(1 - a.shade / 100) * 0.35" /></svg>
      <div class="t24" :style="{ color: a.fg }">{{ p.text }}</div>
    </div>
    <template v-else-if="p.kind === 'field'">
      <div class="t14 ink">{{ p.text }}</div>
      <div class="inp" :style="{ borderColor: a.line }"></div>
      <div class="t14 ink sub">填错时</div>
      <div :class="['inp', 'bad', { shake: a.err === 'shake' }]"></div>
      <div v-if="a.err === 'tip'" class="t14 tip">{{ p.tip }}</div>
    </template>
    <template v-else-if="p.kind === 'status'">
      <div v-for="(s, i) in p.states" :key="s[0]" class="st t14 ink"><span>{{ s[0] }}</span><i :class="{ big: a.cue === 'big' }" :style="{ background: i ? '#C8452F' : '#3E8E41' }" /><span v-if="a.cue === 'text'">{{ s[1] }}</span></div>
    </template>
    <div v-else-if="p.kind === 'icons'" class="ic">
      <span class="t14 ink">{{ p.text }}</span>
      <div class="two" :style="{ gap: `${a.gap}px` }">
        <div v-for="(d, i) in GLYPH" :key="i" class="box hit" :style="{ width: `${a.box}px`, height: `${a.box}px` }"><svg viewBox="0 0 24 24" width="20" height="20"><path :d="d" fill="none" stroke="#333333" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg><em v-if="view === 'tap'">{{ a.box }}</em></div>
      </div>
    </div>
    <div v-else-if="p.kind === 'main'" class="main hit" :style="{ background: p.bg, color: a.fg, [a.grow ? 'minHeight' : 'height']: `${a.h}px` }"><span>{{ p.text }}</span><em v-if="view === 'tap'">{{ a.h }}</em></div>
    <div v-else class="link hit" :style="{ color: a.fg, minHeight: `${a.h}px` }"><u>{{ p.text }}</u><em v-if="view === 'tap'">{{ a.h }}</em></div>
  </div>
</template>

<script setup>
defineProps({ p: { type: Object, required: true }, a: { type: Object, required: true }, view: { type: String, default: 'normal' } })
const GLYPH = ['M4 20h4L19 9l-4-4L4 16zM13 7l4 4', 'M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13M10 11v5M14 11v5']   // 鉛筆、垃圾桶
</script>

<style scoped>
.pt { min-width: 0; } .t24 { font-size: calc(24px * var(--k)); line-height: 1.3; font-weight: 700; overflow-wrap: anywhere; } .t14 { font-size: calc(14px * var(--k)); line-height: 1.5; overflow-wrap: anywhere; } .ink { color: #222222; } .sub { margin-top: 8px; }
.hero { position: relative; min-height: 96px; padding: 12px; box-sizing: border-box; border-radius: 10px; overflow: hidden; display: flex; align-items: flex-end; } .hill { position: absolute; left: 0; right: 0; bottom: 0; width: 100%; height: 60%; } .hero .t24 { position: relative; }
.inp { height: 44px; margin-top: 4px; box-sizing: border-box; border: 2px solid; border-radius: 8px; } .inp.bad { border-color: #c62828; } .inp.shake { animation: sk .5s 3; } .tip { color: #b3261e; margin-top: 4px; } @keyframes sk { 25% { transform: translateX(-4px); } 75% { transform: translateX(4px); } }
.st { display: flex; align-items: center; gap: 8px; padding: 4px 0; } .st i { width: 10px; height: 10px; border-radius: 50%; flex-shrink: 0; } .st i.big { width: 18px; height: 18px; }
.ic { display: flex; align-items: center; justify-content: space-between; gap: 8px; } .two { display: flex; flex-shrink: 0; } .box { display: flex; align-items: center; justify-content: center; border-radius: 8px; background: rgba(0,0,0,.07); }
.main { display: flex; align-items: center; justify-content: center; padding: 0 12px; box-sizing: border-box; border-radius: 10px; overflow: hidden; text-align: center; font-weight: 700; font-size: calc(16px * var(--k)); line-height: 1.3; } .main span { min-width: 0; overflow-wrap: anywhere; }
.link { display: inline-flex; align-items: center; font-size: calc(14px * var(--k)); line-height: 1.4; }
.hit { position: relative; } .v-tap .hit { outline: 2px dashed #d6006c; outline-offset: -1px; } .hit em { position: absolute; right: 2px; top: 2px; padding: 0 4px; border-radius: 4px; background: #d6006c; color: #fff; font-size: 11px; line-height: 16px; font-style: normal; font-weight: 700; } .link.hit em { right: auto; left: calc(100% + 4px); }
@media (prefers-reduced-motion: reduce) { .inp.shake { animation: none; } }
</style>
