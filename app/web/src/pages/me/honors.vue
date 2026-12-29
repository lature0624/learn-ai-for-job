<!-- 勳章與稱號頁（2026-12-07 M12-2）：各路線星級、技能勳章（綠／藍／紫，★ 等級，全站獲得率）、超級勳章（橙，即將開放）、
     先驅、可佩戴稱號（點擊佩戴／再點取下）。勳章圖形用 CSS 繪製，不使用任何遊戲的美術素材。
     M12-3（b）2026-12-07：點已獲得的勳章／星級／先驅彈出分享層（豎版／方版預覽、保存圖片、複製驗證鏈接、撤回）；
     新獲得或升級的榮耀（與本機記錄比較，首次只記錄）彈窗提示分享。
     M12-4 2026-12-07：每條路線顯示全站總榜名次摘要，點擊進入 pages/me/rank。
     M12-5（d）2026-12-07：滿 12 個月未再證明的勳章褪色（灰度、只改展示），頂部列出需續證的技能，點擊去技能詳情再做 1 題。 -->
<template>
  <view class="wrap">
    <LoadFail v-if="err" :fail="err" back="/pages/me/honors" @retry="load" />
    <block v-else>
      <view class="card">
        <text class="title">佩戴称号</text>
        <text class="desc" v-if="!view.titles.length">还没有称号</text>
        <view class="titles">
          <view v-for="t in view.titles" :key="t.key" :class="['title-chip', { on: t.on }]" @click="wear(t.key)">{{ t.name }}{{ t.on ? ' ✓' : '' }}</view>
        </view>
      </view>
      <view class="card renew" v-if="view.renew.length">
        <text class="title">续证提醒</text>
        <view v-for="x in view.renew" :key="x.code" class="renew-row" @click="goSkill(x.url)">
          <text :class="['renew-name', { off: x.faded }]">{{ x.name }}</text>
          <text class="renew-text">{{ x.text }} ›</text>
        </view>
      </view>
      <view class="card legend">
        <view v-for="l in legend" :key="l.color" class="lg"><view class="lg-dot" :style="{ background: l.hex }"></view><text>{{ l.name }}</text></view>
      </view>
      <view v-for="r in view.routes" :key="r.route" class="card">
        <text class="title">{{ r.name }}</text>
        <text class="desc">{{ r.starLine }} · 勋章 {{ r.progress }}</text>
        <text class="small" v-if="r.fadeLine">{{ r.fadeLine }}</text>
        <text class="pioneer" v-if="r.pioneer">{{ r.pioneer }}</text>
        <text class="rank-link" @click="openRank(r.route)">全站总榜：{{ ranks[r.route] || '查看' }} ›</text>
        <view class="share-row" v-if="r.stars > 0 || r.pioneer">
          <text v-if="r.stars > 0" class="share-btn" @click="openShare('stars', r.route)">分享路线星级{{ shared['stars:' + r.route] ? '（已公开）' : '' }}</text>
          <text v-if="r.pioneer" class="share-btn" @click="openShare('pioneer', r.route)">分享先驱{{ shared['pioneer:' + r.route] ? '（已公开）' : '' }}</text>
        </view>
        <view class="grid">
          <view v-for="b in r.badges" :key="b.code" :class="['badge', b.cls]" @click="b.earned && openShare('skill', b.code)">
            <view class="medal" :style="{ background: b.color }"><text class="medal-star">{{ b.stars }}</text></view>
            <text class="b-name">{{ b.name }}</text>
            <text class="b-label">{{ b.label }}</text>
            <text class="b-rare" v-if="b.rarity">{{ b.rarity }}</text>
            <text class="b-renew" v-if="b.renew" @click.stop="goSkill('/pages/skills/detail?code=' + encodeURIComponent(b.code))">{{ b.renew }}</text>
            <text class="b-label" v-if="b.version">{{ b.version }}</text>
            <text class="b-renew" v-if="b.update" @click.stop="goSkill('/pages/me/renew?code=' + encodeURIComponent(b.code))">{{ b.update }}</text>
            <text class="b-share" v-if="b.earned">{{ shared['skill:' + b.code] ? '已公开 · 管理' : '分享' }}</text>
          </view>
          <view v-for="s in r.super" :key="s.key" :class="['badge', s.cls]">
            <view class="medal" :style="{ background: s.earned ? '#ff9f1c' : '#3a4768' }"><text class="medal-star">✦</text></view>
            <text class="b-name">{{ s.name }}</text>
            <text class="b-label">超级勋章</text>
          </view>
        </view>
      </view>
    </block>
    <view v-if="sheet" class="mask" @click.self="sheet = null">
      <view class="sheet">
        <text class="title">{{ sheet.title }}</text>
        <text class="desc" v-if="sheet.sub">{{ sheet.sub }}</text>
        <view class="fmt-row">
          <text :class="['fmt', { on: sheet.fmt === 'v' }]" @click="setFmt('v')">竖版</text>
          <text :class="['fmt', { on: sheet.fmt === 's' }]" @click="setFmt('s')">方版</text>
        </view>
        <image :class="['card-img', sheet.fmt === 's' ? 'sq' : 'vt']" :src="sheet.img" mode="aspectFit" @click="saveImage" />
        <view class="btns">
          <text class="btn primary" @click="saveImage">保存图片</text>
          <text class="btn" @click="copyLink">复制验证链接</text>
        </view>
        <view class="btns">
          <text class="btn ghost" @click="openVerify">查看验证页</text>
          <text class="btn danger" @click="revoke">撤回分享</text>
        </view>
        <text class="small">{{ sheet.note }}</text>
        <text class="small close" @click="sheet = null">关闭</text>
      </view>
    </view>
  </view>
</template>

<script setup>
import { IN_APP, openOut } from '../../utils/net.js'
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import LoadFail from '../../components/LoadFail.vue'
import { loadFail } from '../../utils/auth.js'
import { call, store } from '../../utils/session.js'
import { honorsView, nextTitleKey, BADGE_COLORS } from '../../utils/honors.js'
import { rankSummary } from '../../utils/rank.js'
import { heldHonors, loadSeenHonors, saveSeenHonors, newHonors, newHonorText, sharedMap, shareSheet, shareText } from '../../utils/honorshare.js'

const view = ref(honorsView(null))
const err = ref(null)
const shared = ref({})
const sheet = ref(null)
const ranks = ref({})
let lastOut = null
let prompted = false
const legend = [
  { color: 'green', name: '平台初评', hex: BADGE_COLORS.green },
  { color: 'blue', name: '验证通过', hex: BADGE_COLORS.blue },
  { color: 'purple', name: '雇主确认', hex: BADGE_COLORS.purple },
  { color: 'orange', name: '超级勋章', hex: BADGE_COLORS.orange },
]

/** 讀勳章牆。 */
async function load() {
  try {
    const raw = await call('GET', 'me/honors?script=hans')
    view.value = honorsView(raw)
    err.value = null
    await loadShared()
    loadRanks()
    promptNew(raw)
  } catch (e) {
    err.value = loadFail(e)
  }
}

/** 讀已分享清單（失敗不影響勳章牆）。 */
async function loadShared() {
  try {
    shared.value = sharedMap(await call('GET', 'me/honors/shares?script=hans'))
  } catch (e) {
    shared.value = {}
  }
}

/** 讀本人各路線總榜名次摘要（M12-4；失敗不影響勳章牆）。 */
async function loadRanks() {
  try {
    ranks.value = rankSummary(await call('GET', 'me/ranks?script=hans'))
  } catch (e) {
    ranks.value = {}
  }
}

/** 去技能詳情頁續證（M12-5（d））。 */
function goSkill(url) {
  uni.navigateTo({ url })
}

/** 打開某路線的全站總榜。 */
function openRank(route) {
  uni.navigateTo({ url: `/pages/me/rank?route=${encodeURIComponent(route)}` })
}

/** 與本機記錄比較，有新榮耀時提示分享（每次進頁最多提示一次；首次只記錄）。 */
function promptNew(raw) {
  const held = heldHonors(raw)
  const fresh = newHonors(loadSeenHonors(store), held)
  saveSeenHonors(store, held)
  if (!fresh.length || prompted) return
  prompted = true
  uni.showModal({
    title: '恭喜',
    content: newHonorText(fresh) + '，要生成分享图吗？',
    confirmText: '去分享',
    cancelText: '稍后',
    success: (r) => { if (r.confirm) openShare(fresh[0].kind, fresh[0].ref) },
  })
}

/** 生成（或取回）一項榮耀的公開驗證並打開分享層。 */
async function openShare(kind, ref) {
  try {
    lastOut = await call('POST', 'me/honors/share?script=hans', { kind, ref })
    sheet.value = shareSheet(lastOut, 'v')
    shared.value = { ...shared.value, [`${kind}:${ref}`]: lastOut.token }
  } catch (e) {
    uni.showToast({ title: e.message || '生成失败', icon: 'none' })
  }
}

/** 切換豎版／方版。 */
function setFmt(f) {
  sheet.value = shareSheet(lastOut, f)
}

/** 保存圖片：H5 直接觸發下載；其他端預覽後長按保存。 */
function saveImage() {
  const s = sheet.value
  if (!s) return
  if (IN_APP) return openOut(s.img) // App 內不能直接下載，用系統瀏覽器打開保存
  if (typeof document !== 'undefined') {
    const a = document.createElement('a')
    a.href = s.img
    a.download = `pathpilot-${s.token}-${s.fmt}.png`
    document.body.appendChild(a)
    a.click()
    a.remove()
    uni.showToast({ title: '已开始下载；手机上也可长按图片保存', icon: 'none' })
  } else {
    uni.previewImage({ urls: [s.img] })
  }
}

/** 複製驗證鏈接（帶一句說明）。 */
function copyLink() {
  if (!sheet.value) return
  uni.setClipboardData({ data: shareText(sheet.value), success: () => uni.showToast({ title: '已复制', icon: 'none' }) })
}

/** 打開公開驗證頁（與他人看到的一致）。 */
function openVerify() {
  if (!sheet.value) return
  uni.navigateTo({ url: `/pages/badge/verify?t=${encodeURIComponent(sheet.value.token)}` })
}

/** 撤回分享：確認後調用，驗證頁和分享圖即時失效。 */
function revoke() {
  const s = sheet.value
  if (!s) return
  uni.showModal({
    title: '撤回分享',
    content: '撤回后，已发出的验证链接和分享图都会失效。再次分享会生成新链接。',
    success: async (r) => {
      if (!r.confirm) return
      try {
        await call('DELETE', `me/honors/share/${encodeURIComponent(s.token)}?script=hans`)
        sheet.value = null
        await loadShared()
        uni.showToast({ title: '已撤回', icon: 'none' })
      } catch (e) {
        uni.showToast({ title: e.message || '撤回失败', icon: 'none' })
      }
    },
  })
}

/** 佩戴或取下稱號。 */
async function wear(key) {
  try {
    await call('PUT', 'me/title?script=hans', { key: nextTitleKey(view.value.titles, key) })
    await load()
  } catch (e) {
    uni.showToast({ title: '操作失败', icon: 'none' })
  }
}

onShow(load)
</script>

<style scoped>
.wrap { padding: 32rpx; display: flex; flex-direction: column; gap: 24rpx; }
.card { background: var(--panel); border-radius: 20rpx; padding: 32rpx; display: flex; flex-direction: column; }
.title { font-size: 34rpx; font-weight: 600; margin-bottom: 8rpx; }
.desc { font-size: 26rpx; color: var(--mut); }
.small { font-size: 24rpx; color: var(--mut); margin-top: 12rpx; }
.rank-link { margin-top: 8rpx; font-size: 26rpx; color: var(--link); }
.pioneer { margin-top: 8rpx; font-size: 26rpx; color: var(--gold); font-weight: 600; }
.titles { display: flex; flex-wrap: wrap; gap: 16rpx; margin-top: 12rpx; }
.title-chip { padding: 12rpx 24rpx; border-radius: 32rpx; border: 2rpx solid var(--line); font-size: 26rpx; color: var(--text); }
.title-chip.on { border-color: var(--gold); color: var(--link); font-weight: 600; }
.legend { flex-direction: row; flex-wrap: wrap; gap: 24rpx; }
.lg { display: flex; align-items: center; gap: 8rpx; font-size: 24rpx; color: var(--mut); }
.lg-dot { width: 22rpx; height: 22rpx; border-radius: 50%; }
.grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 20rpx; margin-top: 20rpx; }
.badge { display: flex; flex-direction: column; align-items: center; text-align: center; }
.medal { width: 110rpx; height: 110rpx; border-radius: 50%; display: flex; align-items: center; justify-content: center;
  border: 6rpx solid rgba(255, 255, 255, 0.75); box-shadow: inset 0 -8rpx 0 rgba(0, 0, 0, 0.12); }
.medal-star { color: #fff; font-size: 22rpx; letter-spacing: -2rpx; }
.b-green .medal { box-shadow: 0 0 14rpx 4rpx rgba(60, 207, 110, 0.5); }
.b-blue .medal { box-shadow: 0 0 14rpx 4rpx rgba(61, 139, 255, 0.5); }
.b-purple .medal { box-shadow: 0 0 16rpx 6rpx rgba(169, 92, 255, 0.55); }
.b-orange .medal { box-shadow: 0 0 18rpx 6rpx rgba(255, 159, 28, 0.6); }
.b-none, .b-soon { opacity: 0.55; }
.faded .medal { filter: grayscale(0.85); opacity: 0.6; box-shadow: none; }
.b-renew { font-size: 20rpx; color: var(--gold); margin-top: 4rpx; }
.renew-row { display: flex; justify-content: space-between; align-items: center; padding: 16rpx 0; border-top: 2rpx solid var(--line); }
.renew-name { font-size: 26rpx; color: var(--text); }
.renew-name.off { color: var(--mut); }
.renew-text { font-size: 22rpx; color: var(--gold); max-width: 60%; text-align: right; }
.b-name { margin-top: 10rpx; font-size: 24rpx; color: var(--text); }
.b-label { font-size: 22rpx; color: var(--mut); }
.b-rare { font-size: 20rpx; color: var(--mut); }
.b-share { font-size: 20rpx; color: var(--link); margin-top: 4rpx; }
.share-row { display: flex; flex-wrap: wrap; gap: 16rpx; margin-top: 12rpx; }
.share-btn { font-size: 24rpx; color: var(--link); padding: 8rpx 20rpx; border: 2rpx solid var(--gold); border-radius: 28rpx; }
.mask { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.55); z-index: 50; display: flex; align-items: flex-end; }
.sheet { background: var(--panel); width: 100%; max-height: 92vh; overflow-y: auto; border-radius: 24rpx 24rpx 0 0; padding: 32rpx;
  display: flex; flex-direction: column; box-sizing: border-box; }
.fmt-row { display: flex; gap: 16rpx; margin: 16rpx 0; }
.fmt { font-size: 26rpx; padding: 8rpx 28rpx; border-radius: 28rpx; background: var(--sunk); color: var(--text); }
.fmt.on { background: var(--gold); color: var(--ink); }
.card-img { width: 100%; background: var(--sunk); border-radius: 12rpx; }
.card-img.vt { height: 52vh; }
.card-img.sq { height: 40vh; }
.btns { display: flex; gap: 16rpx; margin-top: 16rpx; }
.btn { flex: 1; text-align: center; font-size: 28rpx; padding: 18rpx 0; border-radius: 12rpx; border: 2rpx solid var(--line); color: var(--text); }
.btn.primary { background: var(--gold); border-color: var(--gold); color: var(--ink); }
.btn.danger { color: var(--bad); border-color: var(--line); }
.btn.ghost { color: var(--link); }
.close { text-align: center; margin-top: 16rpx; color: var(--mut); }
</style>
