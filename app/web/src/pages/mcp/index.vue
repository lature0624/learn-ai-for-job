<!-- 用途：M19「连接我的 AI」（2026-12-20）：複製 MCP 地址；已連接的工具和斷開；不支持網頁授權的工具用連接碼。平台不收模型密鑰。
     M21（2026-12-28）：用戶找不到入口，改名「接入我的大模型」並寫成四步；「我的」和「闯关」都有入口。 -->
<template>
  <view class="page">
    <text class="h1">接入我的大模型</text>
    <text class="p">用支持远程 MCP 的 AI 工具连接。我们不会要你的模型密钥。</text>
    <text class="st">1. 复制这个地址</text>
    <view class="url">{{ url || '…' }}</view>
    <view :class="['g-btn', { off: !url }]" @click="copy(url)">复制地址</view>
    <text class="st">2. 在 AI 工具的 MCP 或「连接器」设置里，新增一个，粘贴地址</text>
    <text class="st">3. 弹出授权页时点「同意」，回到这里能看到已连接</text>
    <text class="st">4. 在「闯关」里开始一道协作题，再把这句话发给你的 AI</text>
    <view class="url">{{ ASK_AI }}</view>
    <view class="btn" @click="copy(ASK_AI)">复制这句话</view>
    <text v-if="grants.length" class="nm">已连接</text>
    <text v-if="err" class="err">{{ err }}</text>

    <view v-for="g in grants" :key="g.id" class="item">
      <view class="ib"><text class="nm">{{ g.client }}</text><text class="sm">{{ g.last_used_at ? `最近使用 ${day(g.last_used_at)}` : `${day(g.created_at)} 连接` }}</text></view>
      <text class="act" @click="cut(g)">断开</text>
    </view>

    <text class="alt" @click="more = !more">{{ more ? '收起' : '工具里没有弹出授权页？' }}</text>
    <template v-if="more">
      <text class="p">改用连接码。只显示这一次，90 天有效；别发给别人。</text>
      <view v-if="!token" class="btn" @click="make">生成连接码</view>
      <template v-else>
        <view class="url pre">{{ config(url, token) }}</view>
        <view class="btn" @click="copy(config(url, token))">复制配置</view>
        <view class="btn" @click="copy(token)">只复制连接码</view>
      </template>
    </template>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { ASK_AI, config } from '../../utils/mcp.js'

const url = ref('')
const grants = ref([])
const err = ref('')
const more = ref(false)
const token = ref('')
const day = (s) => String(s).slice(0, 10)
const copy = (data) => data && uni.setClipboardData({ data, showToast: false, success: () => uni.showToast({ title: '已复制', icon: 'none' }) })

async function load() {
  try { const r = await call('GET', 'mcp/grants'); url.value = r.url; grants.value = r.grants; err.value = '' } catch (e) { err.value = e.message }
}
async function make() {
  try { token.value = (await call('POST', 'mcp/manual')).token; load() } catch (e) { err.value = e.message }
}
function cut(g) {
  uni.showModal({ title: '断开连接', content: `断开后「${g.client}」不能再领题和交成果。`, success: async (x) => {
    if (!x.confirm) return
    try { await call('DELETE', `mcp/grants/${g.id}`) } catch (e) { err.value = e.message }
    load()
  } })
}
onShow(() => { if (requireLogin('/pages/mcp/index')) load() })
</script>

<style scoped>
.page { min-height: 100vh; box-sizing: border-box; padding: 20px 16px 40px; background: var(--bg); color: var(--text); display: flex; flex-direction: column; gap: 14px; }
.h1 { font-size: 26px; font-weight: 900; } .p { font-size: 15px; line-height: 1.6; color: var(--mut); }
.url { padding: 14px; border-radius: 14px; background: var(--panel); border: 1px solid var(--line); font-family: monospace; font-size: 14px; word-break: break-all; } .pre { white-space: pre-wrap; font-size: 12px; line-height: 1.6; }
.st { font-size: 15px; line-height: 1.6; font-weight: 700; } .off { opacity: .5; } .err { color: #ffb199; font-size: 14px; }
.item { display: flex; align-items: center; gap: 12px; padding: 12px 14px; border-radius: 16px; background: var(--panel); } .ib { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .nm { font-size: 16px; font-weight: 700; } .sm { font-size: 13px; color: var(--mut); } .act { min-height: 44px; line-height: 44px; padding: 0 8px; color: var(--link); }
.alt { min-height: 44px; line-height: 44px; color: var(--link); font-size: 14px; } .btn { min-height: 48px; display: flex; align-items: center; justify-content: center; border-radius: 14px; background: var(--tint); font-weight: 700; }
</style>
