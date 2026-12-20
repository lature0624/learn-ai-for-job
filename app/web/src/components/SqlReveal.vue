<!-- M17-9③ SQL 取數的講評（F0-2，2026-12-19）：每題列出自己的查詢、錯在哪裡和參考寫法。結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">逐题对照</div>
    <div v-for="x in m.rows" :key="x.title" class="one">
      <b>{{ x.ok ? '✓' : '✗' }} {{ x.title }}</b><p>{{ x.text }}</p><p v-if="x.note" class="no">{{ x.note }}</p>
      <span>你的查询</span><pre>{{ x.yours || '（没有写）' }}</pre>
      <span>参考写法</span><pre>{{ x.good }}</pre>
    </div>
    <p>写法不止一种，结果对就算对。参考是 SQLite 的写法，别的数据库在日期和取整上会有小差别。</p>
  </div>
</template>

<script setup>
defineProps({ m: { type: Object, required: true } })
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 8px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; font-size: 13px; line-height: 1.6; } .h { font-weight: 700; font-size: 15px; }
.one { padding: 10px; border-radius: 10px; background: #f1f3f6; min-width: 0; } .one > b, .one > span { display: block; overflow-wrap: anywhere; } .one > span { margin-top: 6px; font-weight: 600; } p { margin: 0; color: #4a5059; overflow-wrap: anywhere; } .one .no { color: #b4232a; }
pre { margin: 4px 0 0; padding: 8px; border-radius: 8px; background: #0b1220; color: #e8edf8; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 12px; line-height: 1.5; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
