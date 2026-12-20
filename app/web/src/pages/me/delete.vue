<!-- 注銷帳號頁（2026-12-02 M10-1）：說明將刪除的內容 → 勾選已了解 → 點注銷 → 彈窗二次確認 → 立即刪除，清除本地登錄態回「我的」。 -->
<template>
  <view class="wrap">
    <view class="card" v-if="loggedIn">
      <text class="title">注销后将立即删除，无法恢复</text>
      <text class="desc">以下内容会被永久删除：</text>
      <view class="item" v-for="t in items" :key="t"><text>· {{ t }}</text></view>
      <text class="desc gap">你提交的公开学习链接会保留，但不再显示与你有关的任何信息（匿名化）。</text>
      <text class="desc gap">注销后可以用同一手机号重新注册，但会是全新账号，以前的测试记录和技能状态不会恢复。</text>
      <view class="agree" @click="ack = !ack">
        <view :class="['box', { on: ack }]">{{ ack ? '✓' : '' }}</view>
        <text class="agree-text">我已了解注销后上述内容将被删除且无法恢复</text>
      </view>
      <text class="err" v-if="error">{{ error }}</text>
      <view :class="['btn', { off: !enabled }]" @click="confirmDelete">{{ busy ? '正在注销…' : '注销账号' }}</view>
    </view>
    <view class="card" v-else>
      <text class="desc">请先登录，再注销账号。</text>
      <view class="btn login" @click="goLogin">去登录</view>
    </view>
  </view>
</template>

<script setup>
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { DELETE_CONFIRM, DELETE_ITEMS, DELETE_PAGE, canDelete, loginUrl } from '../../utils/auth.js'
import { call, forget, session } from '../../utils/session.js'

const items = DELETE_ITEMS
const ack = ref(false)
const busy = ref(false)
const error = ref('')
const loggedIn = ref(false)
const enabled = computed(() => canDelete(ack.value, busy.value))

onShow(() => { loggedIn.value = !!session() })

/** 未登錄時去登錄，成功後返回注銷頁。 */
function goLogin() {
  uni.navigateTo({ url: loginUrl(DELETE_PAGE) })
}

/** 二次確認後調用注銷接口；成功後清除本地登錄態並回到「我的」。 */
function confirmDelete() {
  error.value = ''
  if (!ack.value) { error.value = '请先勾选“我已了解”'; return }
  if (!enabled.value) return
  uni.showModal({
    title: '确认注销账号？',
    content: '注销后账号和全部记录将立即删除，无法恢复。',
    confirmText: '确认注销',
    confirmColor: '#d93025',
    success: async (r) => {
      if (!r.confirm) return
      busy.value = true
      try {
        await call('POST', 'me/delete', { confirm: DELETE_CONFIRM })
        forget()
        uni.showToast({ title: '账号已注销', icon: 'success' })
        setTimeout(() => uni.reLaunch({ url: '/pages/me/index' }), 800)
      } catch (e) {
        error.value = e.message
      } finally {
        busy.value = false
      }
    },
  })
}
</script>

<style scoped>
.wrap { padding: 32rpx; display: flex; flex-direction: column; }
.card { background: var(--panel); border-radius: 20rpx; padding: 36rpx 32rpx; display: flex; flex-direction: column; }
.title { font-size: 34rpx; font-weight: 600; margin-bottom: 20rpx; color: var(--bad); }
.desc { font-size: 28rpx; color: var(--mut); line-height: 1.6; }
.gap { margin-top: 20rpx; }
.item { font-size: 28rpx; color: var(--text); line-height: 1.8; padding-left: 8rpx; }
.agree { display: flex; align-items: flex-start; margin-top: 32rpx; }
.box { width: 32rpx; height: 32rpx; border: 2rpx solid #9aa0a6; border-radius: 6rpx; margin-right: 14rpx; margin-top: 4rpx;
  font-size: 24rpx; line-height: 32rpx; text-align: center; flex-shrink: 0; }
.box.on { background: #d93025; border-color: var(--line); color: #fff; }
.agree-text { font-size: 26rpx; color: var(--mut); line-height: 1.6; }
.err { margin-top: 16rpx; color: var(--bad); font-size: 26rpx; }
.btn { margin-top: 32rpx; height: 84rpx; line-height: 84rpx; text-align: center; border-radius: 42rpx; background: #d93025; color: #fff; font-size: 30rpx; }
.btn.off { background: var(--off); color: var(--mut); }
.btn.login { background: #1a73e8; }
</style>
