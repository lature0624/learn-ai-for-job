<!-- 學習小組詳情（2026-12-02 M8-4，PRD 4.7 F-COM）：小組信息、邀請碼（複製；組長可重置）、組內帖子、組內發帖、退出。
     數據：/api/groups/{id}、/api/community/posts?group=、POST /api/groups/{id}/leave、POST /api/groups/{id}/invite/reset。 -->
<template>
  <view class="page">
    <view v-if="g" class="card">
      <view class="row"><text class="title">{{ g.name }}</text><text class="tag">{{ g.role }}</text></view>
      <text class="meta">{{ g.skill }} · {{ g.size }} · {{ g.sizeNote }}</text>
      <text v-if="g.intro" class="intro">{{ g.intro }}</text>
      <view class="codebox">
        <text class="meta">邀请码</text>
        <text class="code">{{ g.code }}</text>
        <text class="act" @click="copy">复制</text>
        <text v-if="g.isOwner" class="act" @click="reset">重置</text>
      </view>
    </view>
    <text v-if="err" class="hint err">{{ err }}</text>

    <view v-if="g" class="bar">
      <text class="sub">组内帖子</text>
      <text class="act" @click="newPost">发帖</text>
    </view>
    <view v-for="p in posts" :key="p.id" class="post" @click="openPost(p)">
      <text class="ptitle">{{ p.title }}</text>
      <text class="ex">{{ p.excerpt }}</text>
      <text class="meta">{{ p.meta }} · 回复 {{ p.replies }}</text>
      <text v-if="p.note" class="warn">{{ p.note }}</text>
    </view>
    <text v-if="g && !posts.length" class="hint">组内还没有帖子</text>
    <view v-if="more" class="more" @click="loadPosts(page + 1)">加载更多</view>

    <view v-if="g" class="leave" @click="leave">退出小组</view>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { detailUrl, hasMore, postItem } from '../../utils/community.js'
import { groupItem, groupPostUrl, groupPostsQuery } from '../../utils/groups.js'

let id = 0
const g = ref(null)
const err = ref('')
const posts = ref([])
const page = ref(1)
const more = ref(false)

async function load() {
  try {
    g.value = groupItem((await call('GET', `groups/${id}?script=hans`)).group)
    err.value = ''
    await loadPosts(1)
  } catch (e) {
    g.value = null
    err.value = e.message
  }
}

async function loadPosts(n) {
  try {
    const r = await call('GET', 'community/posts?' + groupPostsQuery(id, n))
    const list = r.items.map(postItem)
    posts.value = n === 1 ? list : posts.value.concat(list)
    page.value = n
    more.value = hasMore(r)
  } catch (e) {
    err.value = e.message
  }
}

function copy() {
  uni.setClipboardData({ data: g.value.code })
}

function reset() {
  uni.showModal({
    title: '重置邀请码', content: '重置后旧邀请码立即失效，已在组内的人不受影响。',
    success: async (m) => {
      if (!m.confirm) return
      try {
        g.value.code = (await call('POST', `groups/${id}/invite/reset?script=hans`)).invite_code
      } catch (e) {
        uni.showToast({ title: e.message, icon: 'none' })
      }
    },
  })
}

function leave() {
  const owner = g.value && g.value.isOwner
  uni.showModal({
    title: '退出小组',
    content: '退出后看不到组内帖子（你发的帖子会留在组内，可先自行删除）。' + (owner ? '组长将转给最早加入的组员；' : '') + '最后一人退出后小组解散。',
    success: async (m) => {
      if (!m.confirm) return
      try {
        await call('POST', `groups/${id}/leave?script=hans`)
        uni.navigateBack()
      } catch (e) {
        uni.showToast({ title: e.message, icon: 'none' })
      }
    },
  })
}

function newPost() {
  uni.navigateTo({ url: groupPostUrl(id) })
}
function openPost(p) {
  uni.navigateTo({ url: detailUrl(p.id) })
}

onLoad((q) => {
  id = Number((q && q.id) || 0)
})
onShow(() => {
  if (!requireLogin('/pages/groups/detail?id=' + id)) return
  load()
})
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding: 10px 0 32px; }
.card { margin: 0 16px; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 8px; }
.row, .bar { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.bar { margin: 16px 16px 0; }
.title { font-size: 16px; font-weight: 600; }
.sub { font-size: 14px; font-weight: 600; }
.tag { flex-shrink: 0; font-size: 11px; padding: 1px 6px; border-radius: 8px; background: var(--tint); color: var(--link); }
.meta { font-size: 12px; color: var(--mut); }
.intro { font-size: 13px; color: var(--text); line-height: 1.6; }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.codebox { display: flex; align-items: center; gap: 10px; padding: 8px 10px; background: var(--bg); border-radius: 8px; }
.code { font-size: 18px; font-weight: 600; letter-spacing: 2px; font-family: monospace; flex: 1; }
.act { font-size: 14px; color: var(--link); }
.post { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 6px; }
.ptitle { font-size: 15px; font-weight: 600; line-height: 1.5; }
.ex { font-size: 13px; color: var(--text); line-height: 1.6; }
.warn { font-size: 12px; color: var(--gold); }
.hint { display: block; margin: 16px; color: var(--mut); font-size: 13px; text-align: center; }
.hint.err { color: var(--bad); }
.more { margin: 12px 16px; text-align: center; font-size: 13px; color: var(--link); }
.leave { margin: 28px 16px 0; text-align: center; font-size: 14px; color: var(--bad); }
</style>
