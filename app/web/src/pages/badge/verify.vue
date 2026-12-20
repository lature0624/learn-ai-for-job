<!-- 榮耀公開驗證頁（2026-12-07 M12-3（b））：/pages/badge/verify?t=<token>，不需登錄。
     有效：榮耀名稱、類型、顏色、★、路線、獲得條件、稀有度、頒發日期、持有人匿名編號與佩戴稱號、英文對照、分享圖、Open Badges 3.0 JSON 鏈接；
     撤回／已不滿足（410）或不存在（404）給出說明。只顯示匿名編號，不含手機號、姓名。整站 noindex。 -->
<template>
  <view class="wrap">
    <view v-if="err" class="card bad">
      <text class="h2">✕ 验证失效 · Not valid</text>
      <text class="small">{{ err }}</text>
    </view>
    <view v-else-if="!v" class="card"><text class="small">验证中…</text></view>
    <template v-else>
      <view class="card ok">
        <text class="okline">✓ 已验证 · Verified by {{ v.issuer }}</text>
        <view class="medal" :style="{ background: v.color }"><text class="medal-star">{{ v.stars || '✦' }}</text></view>
        <text class="name">{{ v.name }}</text>
        <text class="small center">{{ v.kindName }}<text v-if="v.level"> · {{ v.level }}</text><text v-if="v.route"> · {{ v.route }}</text></text>
        <text class="small center en" v-if="v.enName">{{ v.enName }}<text v-if="v.enLevel"> · {{ v.enLevel }}</text></text>
        <text class="rare" v-if="v.rarity">{{ v.rarity }}</text>
      </view>
      <view class="card">
        <view class="kv"><text class="small">持有人 Holder</text><text class="small b">{{ v.holder }}</text></view>
        <view class="kv" v-if="v.title"><text class="small">佩戴称号 Title</text><text class="small b">{{ v.title }}</text></view>
        <view class="kv"><text class="small">颁发日期 Issued</text><text class="small b">{{ v.issued }}</text></view>
        <text class="h3">获得条件 Criteria</text>
        <text class="small">{{ v.criteria }}</text>
        <text class="small pad">此页面实时核对：持有人撤回分享或已不满足条件时，本页立即显示失效。</text>
      </view>
      <view class="card" v-if="v.img">
        <image class="pic" :src="v.img" mode="aspectFit" @click="previewImg" />
      </view>
      <view class="card">
        <text class="link" @click="openOb3">Open Badges 3.0 凭证（JSON-LD）</text>
        <text class="small">机器可读格式，当前未签名。</text>
      </view>
      <text class="foot">Transkill 荣誉验证 · 匿名编号不可反推身份</text>
    </template>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { call } from '../../utils/session.js'
import { verifyView, verifyErrorText } from '../../utils/honorshare.js'

const v = ref(null)
const err = ref('')

/** 按鏈接中的 t 取公開驗證數據（不帶登錄態也可訪問）。 */
onLoad(async (q) => {
  const t = (q && q.t) || ''
  if (!t) {
    err.value = verifyErrorText({ status: 404 })
    return
  }
  try {
    v.value = verifyView(await call('GET', `badge/${encodeURIComponent(t)}?script=hans`))
    if (!v.value) err.value = verifyErrorText({ status: 0 })
  } catch (e) {
    err.value = verifyErrorText(e)
  }
})

function previewImg() {
  uni.previewImage({ urls: [v.value.img] })
}

function openOb3() {
  if (typeof window !== 'undefined') window.open(v.value.ob3, '_blank', 'noopener')
}
</script>

<style scoped>
.wrap { padding-bottom: 32px; }
.card { background: var(--panel); border-radius: 12px; padding: 14px 16px; margin: 10px 16px 0; display: flex; flex-direction: column; }
.card.ok { align-items: center; border: 1px solid var(--line); }
.card.bad { border: 1px solid var(--line); }
.okline { font-size: 13px; color: var(--ok); font-weight: 600; margin-bottom: 12px; }
.medal { width: 88px; height: 88px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
  border: 4px solid rgba(255, 255, 255, 0.8); box-shadow: 0 0 14px 4px rgba(0, 0, 0, 0.12); }
.medal-star { color: #fff; font-size: 16px; }
.name { font-size: 18px; font-weight: 600; margin-top: 10px; text-align: center; }
.center { text-align: center; }
.en { color: var(--mut); }
.rare { font-size: 12px; color: var(--gold); margin-top: 6px; }
.h2 { font-size: 16px; font-weight: 600; margin-bottom: 6px; color: var(--bad); }
.h3 { font-size: 13px; font-weight: 600; margin-top: 10px; }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.b { color: var(--text); font-weight: 600; }
.pad { margin-top: 8px; }
.kv { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.pic { width: 100%; height: 420px; background: var(--sunk); border-radius: 8px; }
.link { font-size: 13px; color: var(--link); }
.foot { display: block; text-align: center; font-size: 11px; color: var(--mut); margin-top: 16px; }
</style>
