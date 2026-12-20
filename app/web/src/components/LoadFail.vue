<!-- 加載失敗卡片（2026-12-13 M15-5）：未登錄給「去登录」按鈕（登錄後回到本頁），其他錯誤顯示原因和「重试」。
     用於勳章、努力線、週榜、總榜等需登錄的頁面；fail 由 utils/auth.js loadFail(e) 生成。 -->
<template>
  <view class="lf">
    <text class="lf-t">{{ fail.text }}</text>
    <view v-if="fail.login" class="lf-b" @click="login">去登录</view>
    <view v-else class="lf-b" @click="$emit('retry')">重试</view>
  </view>
</template>

<script setup>
import { loginUrl } from '../utils/auth.js'

const props = defineProps({ fail: { type: Object, required: true }, back: { type: String, default: '' } })
defineEmits(['retry'])

/** 去登錄頁，成功後返回 back。 */
function login() {
  uni.navigateTo({ url: loginUrl(props.back) })
}
</script>

<style scoped>
.lf { background: var(--panel); border-radius: 20rpx; padding: 48rpx 32rpx; display: flex; flex-direction: column; align-items: center; gap: 28rpx; }
.lf-t { font-size: 28rpx; color: var(--mut); text-align: center; }
.lf-b { min-width: 240rpx; padding: 20rpx 32rpx; border-radius: 999rpx; background: var(--gold); color: var(--ink); font-size: 28rpx; text-align: center; box-sizing: border-box; }
</style>
