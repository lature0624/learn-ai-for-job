<!-- 登錄頁（2026-12-01 M2-1，PRD 4.12 F-ACC）：手機號驗證碼登錄（中國內地 +86／香港 +852），新號碼自動註冊；
     同一設備多帳號提示。短信供應商未定前後端為開發模式（驗證碼不發短信）。 -->
<template>
  <view class="page">
    <text class="title">手机号登录</text>
    <text class="sub">未注册的手机号验证后自动注册</text>

    <view class="field">
      <view class="region" @click="toggleRegion">{{ region.label }}{{ REGIONS.length > 1 ? ' ▾' : '' }}</view>
      <input class="input" type="number" :maxlength="region.len" v-model="phone" placeholder="手机号" />
    </view>
    <view class="field">
      <input class="input" type="number" maxlength="6" v-model="code" placeholder="6 位验证码" />
      <view :class="['send', { off: !canSend }]" @click="sendCode">{{ sendText }}</view>
    </view>

    <view class="agree" @click="agreeTerms = !agreeTerms">
      <view :class="['box', { on: agreeTerms }]">{{ agreeTerms ? '✓' : '' }}</view>
      <text class="agree-text">我已阅读并同意<text class="link" @click.stop="openLegal('terms')">《用户协议》</text>和<text class="link" @click.stop="openLegal('privacy')">《隐私政策》</text></text>
    </view>
    <view class="agree" @click="agreeXborder = !agreeXborder">
      <view :class="['box', { on: agreeXborder }]">{{ agreeXborder ? '✓' : '' }}</view>
      <text class="agree-text">我单独同意将个人信息存储于境外服务器（日本东京），详见《隐私政策》第五部分</text>
    </view>
    <view v-if="devMode" class="note">开发测试阶段：暂不发送短信，验证码请向管理员索取。</view>
    <view v-if="error" class="err">{{ error }}</view>

    <view :class="['btn', { off: !canLogin }]" @click="doLogin">{{ busy ? '登录中…' : '登录' }}</view>
  </view>
</template>

<script setup>
import { API_ORIGIN, IN_APP } from '../../utils/net.js'
import { computed, onUnmounted, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { LEGAL_URLS, LOGIN_REGIONS as REGIONS, consentError, loginBody, multiAccountHint, normalizePhone, sendBtnText, validCode } from '../../utils/auth.js'
import { call, deviceId, remember } from '../../utils/session.js'

const regionIdx = ref(0)
const region = computed(() => REGIONS[regionIdx.value])
const phone = ref('')
const code = ref('')
const left = ref(0)
const sentOnce = ref(false)
const devMode = ref(false)
const busy = ref(false)
const error = ref('')
const agreeTerms = ref(false)   // M10-0：默認不勾選
const agreeXborder = ref(false)
let redirect = ''
let timer = null

onLoad((q) => {
  // H5 路由可能多編碼一層，解到不再含 %2F 為止（最多 3 次）
  redirect = (q && q.redirect) || ''
  for (let i = 0; i < 3 && /%2F/i.test(redirect); i++) redirect = decodeURIComponent(redirect)
})
onUnmounted(() => timer && clearInterval(timer))

const e164 = computed(() => normalizePhone(phone.value, region.value.id))
const canSend = computed(() => !!e164.value && left.value === 0)
const canLogin = computed(() => !!e164.value && validCode(code.value) && !busy.value && !consentError(agreeTerms.value, agreeXborder.value))
const sendText = computed(() => sendBtnText(left.value, sentOnce.value))

/** 切換 +86／+852。 */
function toggleRegion() {
  regionIdx.value = (regionIdx.value + 1) % REGIONS.length
  error.value = ''
}

/** 開始倒計時。 */
function countdown(n) {
  left.value = n
  timer && clearInterval(timer)
  timer = setInterval(() => { left.value -= 1; if (left.value <= 0) { left.value = 0; clearInterval(timer) } }, 1000)
}

/** 獲取驗證碼。 */
async function sendCode() {
  error.value = ''
  if (!e164.value) { error.value = '请输入正确的手机号'; return }
  const ce = consentError(agreeTerms.value, agreeXborder.value)
  if (ce) { error.value = ce; return }
  if (!canSend.value) return
  try {
    const r = await call('POST', 'auth/sms/send', { phone: e164.value })
    sentOnce.value = true
    devMode.value = !!r.dev_mode
    countdown(r.resend_after || 60)
  } catch (e) {
    error.value = e.message
  }
}

/** 驗證碼登錄。 */
async function doLogin() {
  const ce = consentError(agreeTerms.value, agreeXborder.value)
  if (ce) { error.value = ce; return }
  if (!canLogin.value) return
  busy.value = true
  error.value = ''
  try {
    const r = await call('POST', 'auth/login', loginBody(e164.value, code.value, deviceId(), agreeTerms.value, agreeXborder.value))
    remember(r)
    const hint = multiAccountHint(r.other_accounts_on_device)
    if (hint) await new Promise((ok) => uni.showModal({ title: '提示', content: hint, showCancel: false, complete: ok }))
    else uni.showToast({ title: r.is_new ? '注册成功' : '登录成功', icon: 'success' })
    goNext()
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

/** 打開用戶協議／隱私政策靜態頁（M10-0）。 */
function openLegal(kind) {
  // #ifdef H5
  if (IN_APP) window.open(`${API_ORIGIN}/${LEGAL_URLS[kind].slice(2)}`, '_blank') // App：用系統瀏覽器打開
  else window.location.href = LEGAL_URLS[kind]
  // #endif
}

/** 登錄後返回來源頁；沒有來源回到「我的」。 */
function goNext() {
  const tabs = ['/pages/opportunity/index', '/pages/skills/index', '/pages/community/index', '/pages/me/index']
  if (redirect && tabs.includes(redirect.split('?')[0])) return uni.switchTab({ url: redirect.split('?')[0] })
  if (redirect) return uni.redirectTo({ url: redirect })
  if (getCurrentPages().length > 1) return uni.navigateBack()
  uni.switchTab({ url: '/pages/me/index' })
}
</script>

<style scoped>
.page { padding: 56rpx 40rpx; display: flex; flex-direction: column; }
.title { font-size: 44rpx; font-weight: 600; margin-bottom: 12rpx; }
.sub { font-size: 26rpx; color: var(--mut); margin-bottom: 48rpx; line-height: 1.6; }
.field { display: flex; align-items: center; background: var(--panel); border-radius: 16rpx; padding: 0 24rpx; height: 96rpx; margin-bottom: 24rpx; }
.region { font-size: 30rpx; color: var(--text); padding-right: 20rpx; margin-right: 20rpx; border-right: 1px solid var(--line); }
.input { flex: 1; font-size: 30rpx; }
.send { font-size: 28rpx; color: var(--link); padding-left: 20rpx; white-space: nowrap; }
.send.off { color: var(--mut); }
.note { font-size: 24rpx; color: var(--gold); background: var(--gold-soft); border-radius: 12rpx; padding: 16rpx 20rpx; margin-bottom: 16rpx; }
.err { font-size: 26rpx; color: var(--bad); margin-bottom: 16rpx; }
.btn { margin-top: 24rpx; height: 92rpx; line-height: 92rpx; text-align: center; border-radius: 46rpx; background: var(--gold); color: var(--ink); font-size: 32rpx; }
.btn.off { background: var(--off); color: var(--mut); }
.agree { display: flex; align-items: flex-start; margin-bottom: 16rpx; }
.box { width: 32rpx; height: 32rpx; line-height: 32rpx; border: 1px solid #a0a6b1; border-radius: 6rpx; font-size: 24rpx; text-align: center; color: var(--ink); margin: 4rpx 14rpx 0 0; flex-shrink: 0; }
.box.on { background: var(--gold); border-color: var(--gold); }
.agree-text { font-size: 24rpx; color: var(--mut); line-height: 1.6; }
.link { color: var(--link); }
</style>
