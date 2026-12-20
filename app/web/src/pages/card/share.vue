<!-- 技能卡公開分享頁（2026-12-02 M7-5，PRD 4.8 F-CARD）：/pages/card/share?t=<token>，不需登錄。
     只顯示僱主視角（已過 1 題且本人設為顯示的技能、正面來源計數、如何驗證、評審逐條級別、已通過作品成品）；
     不含手機號、失敗記錄；雇主確認的技能突出排前；M8-10：本人打開「對雇主顯示身份」時顯示身份區；鏈接不存在 404、已失效 410 給出說明。整站 noindex。 -->
<template>
  <view class="wrap">
    <view v-if="err" class="card"><text class="h2">无法打开</text><text class="small">{{ err }}</text></view>
    <view v-else-if="!loaded" class="card"><text class="small">加载中…</text></view>
    <template v-else>
      <view class="card">
        <text class="h2">技能卡</text>
        <view class="sum">
          <view v-for="s in v.summary" :key="s.name" class="sum-cell">
            <text class="sum-n">{{ s.n }}</text><text class="small">{{ s.name }}</text>
          </view>
        </view>
        <text v-if="v.consistent" class="small pad ok-t b">✓ {{ v.consistent }} 项技能经复核一致</text>
        <text class="small pad">{{ v.note }}</text>
        <text v-if="v.expires" class="small">本链接有效至 {{ v.expires }}（北京时间）</text>
      </view>
      <view v-if="v.badges.length" class="card">
        <text class="h3">身份</text>
        <text v-for="(x, i) in v.badges" :key="'bg' + i" class="small">· {{ x }}</text>
      </view>
      <view v-for="s in v.profile" :key="s.key" class="card">
        <text class="h3">{{ s.name }}</text>
        <view v-for="(x, i) in s.items" :key="i" class="pe">
          <view class="kv"><text class="li b pt">{{ x.title }}</text><text :class="['tagx', { gold: x.verified }]">{{ x.tag }}</text></view>
          <text class="small">{{ x.meta }}</text>
          <text v-if="x.summary" class="small sm2">{{ x.summary }}</text>
          <text v-if="x.url" class="link" @click="openFile(x)">{{ x.host }}</text>
        </view>
      </view>
      <view v-if="!v.rows.length" class="card"><text class="small">对方暂未公开任何技能。</text></view>
      <view v-for="r in v.rows" :key="r.code" :class="['card', { hl: r.highlight }]">
        <view class="kv"><text class="li b">{{ r.name }}</text><text :class="['tagx', { gold: r.highlight }]">{{ r.stageName }}</text></view>
        <text class="small">{{ r.route }} · {{ r.tier }}<text v-if="r.since"> · {{ r.since }} 达到</text></text>
        <text v-if="r.sources.length" class="small src">{{ r.sources.join(' · ') }}</text>
        <text v-if="r.rechecked" class="small">✓ 已复核：再次测试结果一致</text>
        <text v-if="r.advanced.length" class="small">✓ 进阶技能佐证：已通过{{ r.advanced.join('、') }}</text>
        <text v-if="r.updating" class="small">这项技能的验证正在更新，完成后会重新显示。</text>
        <text v-else class="h3">如何验证</text>
        <text v-for="(x, i) in r.how" :key="'h' + i" class="small">· {{ x }}</text>
        <template v-if="r.points.length">
          <text class="h3">最近一次作品评审</text>
          <view v-for="c in r.points" :key="'p' + c.no" class="kv">
            <text class="small">{{ c.no }}. {{ c.name }}</text><text class="small">{{ c.levelName }}</text>
          </view>
        </template>
        <template v-if="r.files.length">
          <text class="h3">作品</text>
          <view class="files">
            <template v-for="f in r.files" :key="'f' + f.id">
              <image v-if="f.media === 'image'" class="pic" :src="f.url" mode="aspectFit" @click="preview(r, f)" />
              <video v-else-if="f.media === 'video'" class="vid" :src="f.url" controls />
              <text v-else class="link" @click="openFile(f)">查看文件</text>
            </template>
          </view>
        </template>
        <template v-if="r.collab.length">
          <text class="h3">AI 协作方式</text>
          <view v-for="(c, i) in r.collab" :key="'ai' + i">
            <text class="small">· {{ c.tools }}<text v-if="c.rounds">，{{ c.rounds }}</text><text v-if="c.fix">；人工修正：{{ c.fix }}</text></text>
          </view>
        </template>
      </view>
      <text class="foot">Transkill 技能卡 · 各来源分开显示，不合成总分</text>
    </template>
  </view>
</template>

<script setup>
import { computed, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { call } from '../../utils/session.js'
import { publicView, shareErrorText } from '../../utils/card.js'

const data = ref(null)
const loaded = ref(false)
const err = ref('')
const v = computed(() => publicView(data.value))

/** 按鏈接中的 t 取公開技能卡（不帶登錄態也可訪問）。 */
onLoad(async (q) => {
  const t = (q && q.t) || ''
  if (!t) {
    err.value = shareErrorText({ status: 404 })
    return
  }
  try {
    data.value = await call('GET', `card/share/${encodeURIComponent(t)}?script=hans`)
  } catch (e) {
    err.value = shareErrorText(e)
  }
  loaded.value = true
})

function preview(r, f) {
  const urls = r.files.filter((x) => x.media === 'image').map((x) => x.url)
  uni.previewImage({ urls, current: f.url })
}

function openFile(f) {
  if (typeof window !== 'undefined') window.open(f.url, '_blank', 'noopener')
}
</script>

<style scoped>
.wrap { padding-bottom: 32px; }
.card { background: var(--panel); border-radius: 12px; padding: 14px 16px; margin: 10px 16px 0; display: flex; flex-direction: column; }
.card.hl { border: 1px solid var(--line); }
.h2 { font-size: 16px; font-weight: 600; margin-bottom: 6px; }
.h3 { font-size: 13px; font-weight: 600; margin-top: 10px; }
.li { font-size: 15px; color: var(--text); }
.b { font-weight: 600; }
.ok-t { color: var(--link); }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.pad { margin-top: 8px; }
.pe { margin-top: 8px; display: flex; flex-direction: column; } .pt { min-width: 0; word-break: break-word; } .sm2 { white-space: pre-wrap; word-break: break-word; color: var(--text); }
.src { margin-top: 4px; color: var(--text); }
.sum { display: flex; justify-content: space-between; margin-top: 6px; }
.sum-cell { flex: 1; display: flex; flex-direction: column; align-items: center; }
.sum-n { font-size: 22px; font-weight: 600; color: var(--link); }
.kv { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.tagx { font-size: 12px; padding: 2px 8px; border-radius: 10px; background: var(--tint); color: var(--link); white-space: nowrap; }
.tagx.gold { background: var(--gold-soft); color: var(--gold); }
.files { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 6px; }
.pic { width: 100px; height: 100px; background: var(--sunk); border-radius: 6px; }
.vid { width: 100%; height: 200px; }
.link { font-size: 12px; color: var(--link); }
.foot { display: block; text-align: center; font-size: 11px; color: var(--mut); margin-top: 16px; }
</style>
