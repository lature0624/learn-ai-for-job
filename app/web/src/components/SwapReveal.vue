<!-- M17-8 機房換件的講評（E0-1，2026-12-14）：每張工單的結果和參考，再列出自己的操作和參考操作。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">工单</div>
    <div v-for="x in m.orders" :key="x.title" class="one"><b>{{ x.ok ? '✓' : '✗' }} {{ x.title }}</b><span v-if="!x.ok">你的：<em>{{ x.yours }}</em></span><span>参考：{{ x.good }}</span><p v-if="x.note">{{ x.note }}</p></div>
    <div class="h">操作顺序</div>
    <div class="tw"><div :class="['t', { on: !mine }]" @click="mine = false">参考（{{ m.ref.length }} 步）</div><div :class="['t', { on: mine }]" @click="mine = true">你的（{{ m.steps.length }} 步）</div></div>
    <p v-if="mine && !m.steps.length">你还没有动手。</p>
    <div v-for="(s, i) in mine ? m.steps : m.ref" :key="i" class="st"><i>{{ i + 1 }}</i><span>{{ s }}</span></div>
    <p>参考只是其中一种做法，工单的先后可以不同。真实工作要以机型手册和公司规程为准。</p>
  </div>
</template>

<script setup>
import { ref } from 'vue'

defineProps({ m: { type: Object, required: true } })
const mine = ref(false)
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 8px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; font-size: 13px; line-height: 1.6; } .h { font-weight: 700; font-size: 15px; margin-top: 4px; }
.one { padding: 10px; border-radius: 10px; background: #f1f3f6; } .one > b, .one > span { display: block; overflow-wrap: anywhere; } .one em { font-style: normal; font-weight: 700; color: #b4232a; } p { margin: 0; color: #4a5059; }
.tw { display: flex; gap: 8px; } .t { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: #f1f3f6; cursor: pointer; } .t.on { background: #1a1f26; color: #fff; font-weight: 700; }
.st { display: flex; gap: 8px; } .st i { font-style: normal; min-width: 20px; color: #5b6270; text-align: right; } .st span { overflow-wrap: anywhere; min-width: 0; }
</style>
