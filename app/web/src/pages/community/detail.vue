<!-- 帖子詳情頁（2026-12-02 M8-3，PRD 4.7 F-COM）：帖子、回覆（舊到新）、回覆框、舉報、刪除自己的帖子／回覆。
     數據：GET /api/community/posts/{id}；回覆 POST …/replies；舉報 POST /api/community/{post|reply}/{id}/report；刪除 DELETE。 -->
<template>
  <view class="page">
    <text v-if="err" class="hint err">{{ err }}</text>
    <template v-if="v">
      <view class="card">
        <view class="row">
          <text class="title">{{ v.post.title }}</text>
          <text v-if="v.post.is_faq" class="tag">常见问题</text>
        </view>
        <text class="meta">{{ v.post.author ? v.post.author + ' · ' : '' }}{{ v.post.skill_name || v.post.skill_code }} · {{ v.post.kind_name }} · {{ v.post.when }}</text>
        <text v-if="v.post.note" class="warn">{{ v.post.note }}</text>
        <text class="body">{{ v.post.body }}</text>
        <view v-if="v.post.host" class="btn" @click="openWork">打开作品 · {{ v.post.host }}</view>
        <view class="act">
          <text v-if="v.post.mine" class="op" @click="delPost">{{ v.post.kind === 'work' ? '取消发布' : '删除' }}</text>
          <text v-else-if="v.post.status === 'active'" class="op" @click="report('post', v.post)">{{ v.post.reported ? '已举报' : '举报' }}</text>
        </view>
      </view>

      <text class="h2">{{ v.post.unit }}（{{ v.post.replies }}）</text>
      <view v-for="r in v.replies" :key="r.id" class="reply">
        <text class="meta">{{ r.is_op ? (v.post.kind === 'work' ? '作者 · ' : '楼主 · ') : '' }}{{ r.mine ? '我 · ' : '' }}{{ r.when }}</text>
        <text v-if="r.note" class="warn">{{ r.note }}</text>
        <text class="body">{{ r.body }}</text>
        <view class="act">
          <text v-if="r.mine" class="op" @click="delReply(r)">删除</text>
          <text v-else-if="r.status === 'active'" class="op" @click="report('reply', r)">{{ r.reported ? '已举报' : '举报' }}</text>
        </view>
      </view>
      <text v-if="!v.replies.length" class="hint">还没有{{ v.post.unit }}</text>

      <view v-if="v.canReply" class="card">
        <textarea v-model="text" class="ta" :placeholder="`${v.post.kind === 'work' ? '哪里做得好、哪里可以更好' : '写回复'}（${LIMITS.replyMin}–${LIMITS.replyMax} 字，先审核再公开）`" :maxlength="LIMITS.replyMax" />
        <text v-if="replyErr" class="err-t">{{ replyErr }}</text>
        <view :class="['btn', { off: busy }]" @click="sendReply">{{ busy ? '提交中…' : v.post.unit }}</view>
      </view>
      <view v-else-if="!logged && v.post.status === 'active'" class="btn-o" @click="goLogin">登录后{{ v.post.unit }}</view>
    </template>
  </view>
</template>

<script setup>
import { openOut } from '../../utils/net.js'
import { ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { call, requireLogin, session } from '../../utils/session.js'
import { LIMITS, REPORT_REASONS, detailView, validateReply } from '../../utils/community.js'

const id = ref(0)
const v = ref(null)
const err = ref('')
const text = ref('')
const replyErr = ref('')
const busy = ref(false)
const logged = ref(false)
const toast = (title) => uni.showToast({ title, icon: 'none' })
const here = () => `/pages/community/detail?id=${id.value}`

/** 讀帖子和回覆。 */
async function load() {
  logged.value = !!session()
  try {
    v.value = detailView(await call('GET', `community/posts/${id.value}?script=hans`))
    err.value = ''
    uni.setNavigationBarTitle({ title: v.value.post.kind === 'work' ? '作品' : '帖子' })
  } catch (e) {
    v.value = null
    err.value = e.message
  }
}

/** 發回覆：先審後發，提交後重讀（自己能看到「審核中」）。 */
async function sendReply() {
  if (busy.value) return
  const chk = validateReply(text.value)
  if (!chk.ok) return (replyErr.value = chk.error)
  busy.value = true
  replyErr.value = ''
  try {
    await call('POST', `community/posts/${id.value}/replies?script=hans`, chk.body)
    text.value = ''
    toast('已提交，审核通过后公开')
    await load()
  } catch (e) {
    replyErr.value = e.message
  } finally {
    busy.value = false
  }
}

/** 舉報帖子或回覆：選原因後提交；達 3 人自動隱藏。 */
function report(target, x) {
  if (x.reported) return toast('你已经举报过了')
  if (!requireLogin(here())) return
  uni.showActionSheet({
    itemList: REPORT_REASONS.map((r) => r.name),
    success: async (s) => {
      try {
        const res = await call('POST', `community/${target}/${x.id}/report?script=hans`, { reason: REPORT_REASONS[s.tapIndex].value })
        toast(res.hidden ? '已举报，内容已隐藏待处理' : '已举报，感谢反馈')
        if (res.hidden && target === 'post') return uni.navigateBack()
        await load()
      } catch (e) {
        toast(e.message)
      }
    },
  })
}

/** 作品是站外鏈接，打開前先讓用戶看清域名。 */
function openWork() {
  const { url, host } = v.value.post
  uni.showModal({ title: '打开站外链接', content: `${host} 不是本平台的网站，请勿输入密码或付款。`, confirmText: '打开', success: (r) => {
    if (!r.confirm) return
    // #ifdef H5
    openOut(url)
    // #endif
    // #ifndef H5
    uni.setClipboardData({ data: url })
    // #endif
  } })
}

/** 二次確認後執行刪除。 */
function confirmDo(content, fn) {
  uni.showModal({ title: '确认删除', content, success: (r) => r.confirm && fn() })
}
function delPost() {
  confirmDo(v.value.post.kind === 'work' ? '取消发布后，别人的点评会一起删除，不能恢复。' : '删除后帖子和其下回复都不再显示，不能恢复。', async () => {
    try {
      await call('DELETE', `community/posts/${id.value}?script=hans`)
      toast('已删除')
      uni.navigateBack()
    } catch (e) {
      toast(e.message)
    }
  })
}
function delReply(r) {
  confirmDo('删除这条回复？', async () => {
    try {
      await call('DELETE', `community/replies/${r.id}?script=hans`)
      toast('已删除')
      await load()
    } catch (e) {
      toast(e.message)
    }
  })
}
function goLogin() {
  requireLogin(here())
}

onLoad((q) => {
  id.value = Number((q && q.id) || 0)
})
onShow(load)
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding: 10px 0 32px; }
.card { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 8px; }
.row { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
.title { font-size: 17px; font-weight: 700; line-height: 1.5; }
.tag { flex-shrink: 0; font-size: 11px; padding: 1px 6px; border-radius: 8px; background: var(--gold-soft); color: var(--gold); }
.meta { font-size: 12px; color: var(--mut); }
.warn { font-size: 12px; color: var(--gold); }
.body { font-size: 14px; line-height: 1.75; white-space: pre-wrap; word-break: break-word; }
.act { display: flex; justify-content: flex-end; }
.op { font-size: 12px; color: var(--mut); padding: 4px 0; }
.h2 { display: block; padding: 18px 16px 0; font-size: 15px; font-weight: 700; }
.reply { margin: 8px 16px 0; padding: 12px 14px; background: var(--panel); border-radius: 10px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 4px; }
.hint { display: block; margin: 16px; color: var(--mut); font-size: 13px; text-align: center; }
.hint.err { color: var(--bad); }
.ta { border: 1px solid var(--line); border-radius: 8px; padding: 8px; font-size: 14px; width: auto; height: 90px; }
.err-t { font-size: 13px; color: var(--bad); }
.btn { min-height: 40px; border-radius: 10px; background: var(--gold); color: var(--ink); display: flex; align-items: center; justify-content: center; font-size: 14px; }
.btn.off { background: var(--off); }
.btn-o { margin: 16px; min-height: 40px; border-radius: 10px; border: 1px solid var(--gold); color: var(--link); display: flex; align-items: center; justify-content: center; font-size: 14px; }
</style>
