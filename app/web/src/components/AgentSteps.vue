<!-- M17-3b 智能體的運行記錄（2026-12-14）：逐步列出做了什麼、對象、返回。pick＝可以點選一步；on＝選中的一步；bad＝講評時標出的錯步。 -->
<template>
  <div class="st">
    <div v-for="(s, i) in steps" :key="i" :class="['s', { can: pick, on: on === i, bad: bad === i }]" :data-op="pick ? `rs-${i}` : null" @click="pick && $emit('pick', i)">
      <i>{{ i + 1 }}</i><div><b>{{ s[0] }}</b> <span class="a">{{ s[1] }}</span><div class="r">{{ s[2] }}</div></div>
    </div>
  </div>
</template>

<script setup>
defineProps({ steps: { type: Array, required: true }, pick: { type: Boolean, default: false }, on: { type: Number, default: -1 }, bad: { type: Number, default: -1 } })
defineEmits(['pick'])
</script>

<style scoped>
.st { display: flex; flex-direction: column; gap: 4px; font-size: 13px; line-height: 1.55; }
.s { display: grid; grid-template-columns: 22px minmax(0, 1fr); gap: 8px; padding: 6px 8px; border-radius: 8px; border: 2px solid transparent; background: rgba(127,140,165,.14); overflow-wrap: anywhere; }
.s.can { min-height: 44px; box-sizing: border-box; cursor: pointer; } .s.on { border-color: #ffd166; } .s.bad { border-color: #d64545; }
.s i { font-style: normal; opacity: .75; font-variant-numeric: tabular-nums; } .r { opacity: .88; }
</style>
