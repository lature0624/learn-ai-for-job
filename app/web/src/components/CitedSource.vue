<!-- M13-2（b）引用題出處（2026-12-11）：作答頁、結果頁題目標題下顯示「本题改编自…」、許可、原文鏈接和修改說明；
     非引用題（attribution 為空）不渲染。H5 點「原文」新窗口打開，其他端複製鏈接。 -->
<template>
  <view v-if="v" class="cited">
    <text class="small">{{ v.text }}<text v-if="v.license"> · {{ v.license }}</text></text>
    <text class="small">{{ v.modified }}<text v-if="v.url" class="link" @click="open"> · 原文</text></text>
  </view>
</template>

<script setup>
import { openOut } from '../utils/net.js'
import { computed } from 'vue'
import { citedView } from '../utils/cited.js'

const props = defineProps({ a: { type: Object, default: null } })
const v = computed(() => citedView(props.a))

/** 打開原文鏈接（只允許 https）。 */
function open() {
  // #ifdef H5
  openOut(v.value.url)
  // #endif
  // #ifndef H5
  uni.setClipboardData({ data: v.value.url, success: () => uni.showToast({ title: '已复制原文链接', icon: 'none' }) })
  // #endif
}
</script>

<style scoped>
.cited { display: flex; flex-direction: column; margin: 2px 0 6px; }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.link { color: var(--link); }
</style>
