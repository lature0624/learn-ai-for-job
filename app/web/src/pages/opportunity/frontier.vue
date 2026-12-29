<!-- 「前沿」頁（M17-4，2026-12-29）：每週從招聘裡看出新技術：誰在要、一句招聘原句、去哪一關學。數據 /api/frontier（免登錄）；口徑寫在「数据说明」。 -->
<template>
  <view class="page g-wide">
    <LoadFail v-if="err" :fail="err" back="/pages/opportunity/frontier" @retry="load" />
    <template v-if="d">
      <view class="top"><text class="h1">雇主最近在要什么</text><text class="sub">{{ weekText(d) }}</text></view>
      <scroll-view scroll-x class="rts">
        <view :class="['rt', { on: !route }]" @click="route = ''">全部</view>
        <view v-for="r in ROUTES" :key="r.id" :class="['rt', { on: r.id === route }]" @click="route = r.id">{{ r.name }}</view>
      </scroll-view>
      <view v-for="g in groups" :key="g.id" class="grp">
        <text class="h">{{ g.name }}</text>
        <view v-for="x in g.items" :key="x.name" class="card">
          <view class="r"><text class="n">{{ x.name }}</text><text class="f">{{ firmsText(x) }}</text></view>
          <text v-if="x.what" class="p">{{ x.what }}</text>
          <text v-if="x.quote" class="q">“{{ x.quote.text }}” {{ x.quote.market }}</text>
          <view v-if="x.skills.length || x.url" class="go"><view v-if="x.url" class="b" @click="openOut(x.url)">看官方更新 ›</view><view v-for="s in x.skills" :key="s.code" class="b" @click="learn(s.code)">去学：{{ s.name }} ›</view></view>
        </view>
      </view>
      <view v-if="!groups.length" class="card"><text class="p">这条路线本周没有。</text></view>
    </template>
  </view>
</template>

<script setup>
import { computed, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import LoadFail from '../../components/LoadFail.vue'
import { call } from '../../utils/session.js'
import { openOut } from '../../utils/net.js'
import { loadFail } from '../../utils/auth.js'
import { ROUTES } from '../../utils/skills.js'
import { firmsText, frontierView, weekText } from '../../utils/frontier.js'

const d = ref(null)
const err = ref(null)
const route = ref('')
const groups = computed(() => frontierView(d.value, route.value))

async function load() {
  try { d.value = await call('GET', 'frontier?script=hans'); err.value = null } catch (e) { err.value = loadFail(e) }
}
const learn = (code) => uni.navigateTo({ url: `/pages/skills/detail?code=${encodeURIComponent(code)}` })
onLoad(load)
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding: 1px 0 32px; box-sizing: border-box; }
.top { margin: 16px 16px 0; display: flex; flex-direction: column; gap: 4px; } .h1 { font-size: 24px; font-weight: 900; } .sub { font-size: 13px; color: var(--mut); }
.rts { margin: 14px 0 0; padding: 0 16px; box-sizing: border-box; white-space: nowrap; width: 100%; } .rt { display: inline-block; min-height: 40px; line-height: 40px; padding: 0 14px; margin-right: 8px; border-radius: 20px; border: 1px solid var(--line); font-size: 14px; } .rt.on { background: var(--gold); color: var(--ink); font-weight: 700; }
.grp { margin: 20px 16px 0; display: flex; flex-direction: column; gap: 10px; } .h { font-size: 18px; font-weight: 800; color: var(--gold); }
.card { padding: 14px 16px; border-radius: 16px; background: var(--panel); border: 1px solid var(--line); display: flex; flex-direction: column; gap: 8px; } .page > .card { margin: 20px 16px 0; }
.r { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; } .n { font-size: 16px; font-weight: 800; word-break: break-word; } .f { font-size: 13px; color: var(--ok); white-space: nowrap; }
.p { font-size: 14px; line-height: 1.6; } .q { font-size: 13px; line-height: 1.6; color: var(--mut); word-break: break-word; }
.go { display: flex; flex-wrap: wrap; gap: 4px 16px; } .b { min-height: 40px; line-height: 40px; font-size: 14px; color: var(--link); }
</style>
