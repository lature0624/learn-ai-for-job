<!-- M17-12b AI 固件把關的講評（2026-12-14）：逐處列出 AI 寫的、自己改的、參考寫法、問題在哪、哪些用例測得出來。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">逐行讲评 · {{ m.name }}</div>
    <div v-for="b in m.bugs" :key="b.line" class="one">
      <div class="t"><b>第 {{ b.line }} 行</b><span :class="b.ok ? 'ok' : 'no'">{{ b.ok ? '改好了' : b.you === b.ai ? '没有改' : '没改对' }}</span></div>
      <div class="c bad"><em>AI 写的</em><code>{{ b.ai }}</code></div>
      <div v-if="b.you !== b.ai" :class="['c', { good: b.ok, bad: !b.ok }]"><em>你改的</em><code>{{ b.you }}</code></div>
      <div v-if="!b.ok" class="c good"><em>参考</em><code>{{ b.best }}</code></div>
      <p>{{ b.why }}。</p>
      <p class="s">能测出来的用例：{{ b.seen.join('、') }}</p>
    </div>
    <div v-for="x in m.extra" :key="`x${x.line}`" class="one">
      <div class="t"><b>第 {{ x.line }} 行</b><span class="no">{{ x.bad ? '原来没问题，改错了' : '原来没问题，不用改' }}</span></div>
      <div class="c"><em>AI 写的</em><code>{{ x.ai }}</code></div><div class="c"><em>你改的</em><code>{{ x.you }}</code></div>
    </div>
    <p v-if="m.best.length">上板用例：你选了 {{ m.tests.length ? m.tests.join('、') : '0 条' }}。参考选法是 {{ m.best.join('、') }}，能测全的选法不止一种。</p>
    <p>AI 说“测过了”不算数，要自己拿需求和器件资料去核对，再用测试证明。</p>
  </div>
</template>

<script setup>
defineProps({ m: { type: Object, required: true } })
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 12px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; } .h { font-weight: 700; font-size: 15px; }
.one { display: flex; flex-direction: column; gap: 6px; padding-top: 10px; border-top: 1px solid #e3e6eb; } .t { display: flex; align-items: center; gap: 10px; font-size: 14px; } .ok { color: #14713d; font-weight: 700; } .no { color: #b4232a; font-weight: 700; }
.c { display: flex; gap: 10px; padding: 7px 10px; border-radius: 8px; background: #f1f3f6; font-size: 13px; line-height: 1.5; } .c em { flex: none; width: 46px; font-style: normal; font-size: 12px; line-height: 20px; color: #4a5059; } .c code { min-width: 0; font-family: ui-monospace, Menlo, Consolas, monospace; overflow-wrap: anywhere; } .c.bad { background: #fdecec; } .c.good { background: #e6f5ec; }
p { margin: 0; font-size: 13px; line-height: 1.7; } .s { color: #4a5059; }
</style>
