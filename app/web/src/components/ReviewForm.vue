<!-- 評審表單（2026-12-02 M6-6）：評分表每條 4 級＋理由、成品逐項符合／不符合（不符合須寫原因）、總評；
     peer（同行評審）另有圈點列表（可對應評分條目、備註）和「嚴重不合格」。直接修改傳入的 form（reactive）。 -->
<template>
  <view>
    <view class="card">
      <text class="h2">按评分表评级</text>
      <text class="small">每条 1–4 级，理由必填；每条达到「合格」（3 级）且成品都符合要求才算通过。</text>
      <view v-for="c in form.criteria" :key="'c' + c.no" class="sub">
        <text class="li">{{ c.no }}. {{ c.name }}</text>
        <view class="chips">
          <view v-for="l in LEVELS" :key="l.v" :class="['chip', { on: c.level === l.v }]" @click="!readonly && (c.level = l.v)">{{ l.v }} {{ l.name }}</view>
        </view>
        <textarea v-model="c.reason" class="ta" :disabled="readonly" maxlength="1000" placeholder="理由（必填）" auto-height />
      </view>
    </view>
    <view v-if="form.deliverables.length" class="card">
      <text class="h2">成品逐项判断</text>
      <view v-for="d in form.deliverables" :key="'d' + d.no" class="sub">
        <text class="li">成品 {{ d.no }}<text v-if="d.name"> · {{ d.name }}</text></text>
        <view class="chips">
          <view :class="['chip', { on: d.ok === true }]" @click="!readonly && (d.ok = true)">符合要求</view>
          <view :class="['chip', { on: d.ok === false }]" @click="!readonly && (d.ok = false)">不符合要求</view>
        </view>
        <textarea v-model="d.reason" class="ta" :disabled="readonly" maxlength="1000" :placeholder="d.ok === false ? '原因（必填）' : '说明（可选）'" auto-height />
      </view>
    </view>
    <view v-if="peer && form.marks.length" class="card">
      <text class="h2">圈点（{{ form.marks.length }}）</text>
      <view v-for="(m, i) in form.marks" :key="'mk' + i" class="sub">
        <view class="row">
          <text class="li">圈点 {{ i + 1 }}<text v-if="m.t != null">（{{ m.t }} 秒）</text></text>
          <text v-if="!readonly" class="del" @click="form.marks.splice(i, 1)">删除</text>
        </view>
        <view class="chips">
          <view v-for="c in form.criteria" :key="'mc' + c.no" :class="['chip', 'sm', { on: m.criterion === c.no }]"
                @click="!readonly && (m.criterion = m.criterion === c.no ? null : c.no)">第 {{ c.no }} 条</view>
        </view>
        <input v-model="m.note" class="in" :disabled="readonly" maxlength="200" placeholder="备注（可选）" />
      </view>
    </view>
    <view class="card">
      <text class="h2">总评</text>
      <textarea v-model="form.summary" class="ta" :disabled="readonly" maxlength="2000" placeholder="总评（必填）" auto-height />
      <template v-if="peer">
        <view class="row sev" @click="!readonly && (form.severe = !form.severe)">
          <text :class="['check', { on: form.severe }]">{{ form.severe ? '☑' : '☐' }}</text>
          <text class="li">严重不合格（抄袭、与简报完全无关、违规内容等；判此项即不通过）</text>
        </view>
        <textarea v-if="form.severe" v-model="form.severeReason" class="ta" :disabled="readonly" maxlength="1000" placeholder="严重不合格的原因（必填）" auto-height />
      </template>
      <text v-if="verdict" class="small">按你的评级，本人结论：{{ verdict }}</text>
    </view>
  </view>
</template>

<script setup>
import { computed } from 'vue'
import { LEVELS, localVerdict } from '../utils/review.js'

const props = defineProps({ form: { type: Object, required: true }, peer: Boolean, readonly: Boolean })
const verdict = computed(() => localVerdict(props.form))
</script>

<style scoped>
.card { background: var(--panel); border-radius: 12px; padding: 14px 16px; margin: 10px 16px 0; display: flex; flex-direction: column; }
.h2 { font-size: 16px; font-weight: 600; margin-bottom: 6px; }
.li { font-size: 13px; line-height: 1.6; color: var(--text); }
.small { font-size: 12px; color: var(--mut); line-height: 1.5; margin-top: 4px; }
.sub { margin-top: 10px; display: flex; flex-direction: column; }
.row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.chip { font-size: 12px; padding: 4px 10px; border-radius: 14px; background: var(--sunk); color: var(--text); }
.chip.sm { padding: 2px 8px; }
.chip.on { background: var(--gold); color: var(--ink); }
.ta { width: 100%; min-height: 48px; margin-top: 6px; padding: 6px 8px; box-sizing: border-box; background: var(--sunk); border-radius: 6px; font-size: 13px; }
.in { margin-top: 6px; padding: 4px 8px; background: var(--sunk); border-radius: 6px; font-size: 13px; height: 32px; }
.del { color: var(--bad); font-size: 12px; }
.sev { justify-content: flex-start; margin-top: 10px; }
.check { font-size: 18px; color: var(--mut); }
.check.on { color: var(--bad); }
</style>
