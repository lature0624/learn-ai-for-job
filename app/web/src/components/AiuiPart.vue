<!-- M17-11③ AI 頁面上的一處元素（G1-3，2026-12-20）：按設定即時畫出來。作答頁和講評共用；long＝放很長的名稱。 -->
<template>
  <div class="pt" :data-kind="p.kind">
    <template v-if="p.kind === 'fact'"><div class="num">{{ a.num }}</div><div v-if="a.claim" class="claim">🏅 {{ p.claim }}</div></template>
    <template v-else-if="p.kind === 'list'"><div v-for="s in long ? p.long : p.short" :key="s" class="it"><div :class="['nm', a.wrap]">{{ s }}</div></div></template>
    <template v-else-if="p.kind === 'pick'">
      <div class="lb">{{ p.label }}</div>
      <div v-for="(s, i) in p.items" :key="s" class="op"><i :class="[a.comp, { on: !i }]"><b v-if="!i && a.comp === 'check'">✓</b></i>{{ s }}</div>
    </template>
    <div v-else-if="p.kind === 'menu'" class="menu"><template v-for="(s, i) in p.items" :key="s"><div v-if="a[`m${i}`]" class="mi">{{ s }}</div></template></div>
    <div v-else-if="p.kind === 'btns'" class="btns"><div class="b fill" :style="{ borderRadius: `${a.radius}px` }">{{ p.main }}</div><div :class="['b', a.second]" :style="{ borderRadius: `${a.radius}px` }">{{ p.second }}</div></div>
    <template v-else-if="p.kind === 'danger'">
      <div class="del">{{ a.label }}</div>
      <div v-if="a.act === 'confirm'" class="ask"><span>确定要继续吗？</span><span class="yn"><u>先不</u><u class="red">{{ a.label }}</u></span></div>
      <div v-else class="toast"><span>{{ p.done }}</span><u v-if="a.act === 'undo'">撤销（10 秒）</u></div>
    </template>
    <div v-else class="st"><div class="pic">{{ p.kind === 'empty' ? '📭' : '📡' }}</div><div>{{ a.msg }}</div><div v-if="a.go" class="b fill">{{ p.btn }}</div></div>
  </div>
</template>

<script setup>
defineProps({ p: { type: Object, required: true }, a: { type: Object, required: true }, long: { type: Boolean, default: false } })
</script>

<style scoped>
.pt { min-width: 0; overflow: hidden; color: #222222; font-size: 14px; line-height: 1.5; overflow-wrap: anywhere; } .num { font-size: 20px; font-weight: 700; } .claim { display: inline-block; margin-top: 4px; padding: 2px 8px; border-radius: 6px; background: #fff0cc; color: #6b4700; font-size: 13px; }
.it { padding: 8px 0; border-bottom: 1px solid #dddddd; } .nm.over { white-space: nowrap; width: max-content; } .nm.cut { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.lb { font-weight: 700; } .op { display: flex; align-items: center; gap: 8px; padding: 4px 0; } .op i { width: 18px; height: 18px; box-sizing: border-box; border: 2px solid #666666; flex-shrink: 0; display: flex; align-items: center; justify-content: center; font-style: normal; font-size: 12px; line-height: 1; color: #ffffff; }
.op .radio { border-radius: 50%; } .op .radio.on { border: 5px solid #1b64b0; } .op .check { border-radius: 4px; } .op .check.on { background: #1b64b0; border-color: #1b64b0; } .op .switch { width: 34px; border-radius: 9px; border: none; background: #b5b5b5; position: relative; } .op .switch::after { content: ''; position: absolute; left: 2px; top: 2px; width: 14px; height: 14px; border-radius: 50%; background: #ffffff; } .op .switch.on { background: #1b64b0; } .op .switch.on::after { left: 18px; }
.menu { display: flex; flex-wrap: wrap; gap: 8px; } .mi { padding: 8px 10px; border-radius: 8px; background: #eef1f5; }
.btns { display: flex; gap: 8px; } .b { flex: 1; min-width: 0; min-height: 44px; padding: 6px 10px; box-sizing: border-box; display: flex; align-items: center; justify-content: center; text-align: center; font-weight: 700; border: 2px solid #1b64b0; color: #1b64b0; border-radius: 12px; } .b.fill { background: #1b64b0; color: #ffffff; }
.del { min-height: 36px; display: flex; align-items: center; color: #b3261e; font-weight: 700; } .ask, .toast { margin-top: 2px; padding: 8px 10px; border-radius: 10px; display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 12px; font-size: 13px; } .ask { background: #f1f1f1; border: 1px solid #cccccc; } .toast { background: #333333; color: #ffffff; } .yn { display: flex; gap: 12px; } .red { color: #b3261e; }
.st { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 18px 8px; text-align: center; } .st .b { flex: none; min-width: 140px; } .pic { font-size: 32px; line-height: 1.2; }
</style>
