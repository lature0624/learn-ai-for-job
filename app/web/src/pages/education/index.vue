<!-- 用途：M19-12 教育背景（2026-12-20）：自己填學校、專業、學歷、在讀／畢業、年份；可用學校郵箱驗證碼，或學信網報告／學生證截圖驗證。
     沒有記錄時直接顯示填寫表單；同一時間只展開一件事（填寫或驗證）。數據：/api/education。 -->
<template>
  <view class="page">
    <text v-if="err" class="err">{{ err }}</text>

    <template v-if="!form">
      <view v-for="x in items" :key="x.id" class="card">
        <view class="top"><text class="nm">{{ x.title }}</text><text :class="['tag', x.cls]">{{ x.tag }}</text></view>
        <text class="sm">{{ x.meta }}</text>
        <text v-if="x.note" class="err">{{ x.note }}</text>

        <template v-if="cur === x.id">
          <view class="seg">
            <view v-if="data.email_open" :class="['sb', { on: way === 'email' }]" @click="way = 'email'">学校邮箱</view>
            <view v-for="k in data.kinds" :key="k.code" :class="['sb', { on: way === k.code }]" @click="way = k.code">{{ k.name }}</view>
          </view>
          <template v-if="way === 'email'">
            <input v-model="email" class="ipt" placeholder="学校邮箱" :maxlength="200" />
            <input v-if="sentTo" v-model="code" class="ipt" type="number" placeholder="6 位验证码" :maxlength="6" />
            <text v-if="sentTo" class="sm">已发到 @{{ sentTo }}，没收到请看垃圾邮件</text>
            <text v-if="msg" class="err">{{ msg }}</text>
            <view v-if="sentTo" :class="['g-btn', { off: busy }]" @click="verify(x)">验证</view>
            <view :class="[sentTo ? 'btn' : 'g-btn', { off: busy || wait > 0 }]" @click="send(x)">{{ wait > 0 ? `${wait} 秒后可重发` : sentTo ? '重新发送' : '发送验证码' }}</view>
          </template>
          <template v-else>
            <text class="sm">{{ EDU_MASK }}</text>
            <view class="thumbs">
              <view v-for="f in x.files" :key="f.url" class="thumb"><image :src="f.url" mode="aspectFit" class="timg" /><text class="act" @click="drop(x, f.n)">删除</text></view>
              <view v-if="x.files.length < PROOF_LIMITS.maxFiles" :class="['add', { off: busy }]" @click="pick(x)">＋ 截图</view>
            </view>
            <view class="check" @click="masked = !masked; msg = ''"><text :class="['box', { on: masked }]">{{ masked ? '✓' : '' }}</text><text class="sm">我已打码</text></view>
            <text v-if="msg" class="err">{{ msg }}</text>
            <view :class="['g-btn', { off: busy }]" @click="submit(x)">提交审核</view>
          </template>
        </template>
        <view v-else-if="x.canVerify" class="g-btn" @click="open(x)">去验证</view>

        <view class="row">
          <text v-if="cur === x.id" class="act" @click="cur = 0">收起</text>
          <text v-if="x.status === 'pending'" class="act" @click="withdraw(x)">撤回审核</text>
          <text v-else class="act" @click="edit(x)">修改</text>
          <text class="act del" @click="remove(x)">删除</text>
        </view>
      </view>
      <view v-if="loaded && !cur && items.length < data.max" class="btn" @click="edit(null)">＋ 添加教育背景</view>
    </template>

    <view v-else class="card">
      <text class="h">{{ editing ? '修改教育背景' : '添加教育背景' }}</text>
      <input v-model="form.school" class="ipt" placeholder="学校全称" :maxlength="EDU_LIMITS.schoolMax" />
      <input v-model="form.major" class="ipt" placeholder="专业" :maxlength="EDU_LIMITS.majorMax" />
      <view class="seg"><view v-for="d in data.degrees" :key="d.code" :class="['sb', { on: form.degree === d.code }]" @click="form.degree = d.code">{{ d.name }}</view></view>
      <view class="seg"><view :class="['sb', { on: form.studying }]" @click="form.studying = true">在读</view><view :class="['sb', { on: !form.studying }]" @click="form.studying = false">已毕业</view></view>
      <view class="years">
        <picker class="pk" :range="starts" :value="starts.indexOf(form.start_year)" @change="form.start_year = starts[$event.detail.value]"><view class="ipt yr">{{ form.start_year }} 年入学</view></picker>
        <picker class="pk" :range="ends" :value="ends.indexOf(form.end_year)" @change="form.end_year = ends[$event.detail.value]"><view class="ipt yr">{{ form.end_year }} 年{{ form.studying ? '预计毕业' : '毕业' }}</view></picker>
      </view>
      <text v-if="editing && editing.status === 'verified'" class="sm">改学校、专业或学历后要重新验证</text>
      <text v-if="msg" class="err">{{ msg }}</text>
      <view :class="['g-btn', { off: busy }]" @click="save">保存</view>
      <view v-if="items.length" class="btn" @click="form = null">取消</view>
    </view>
  </view>
</template>

<script setup>
import { computed, onUnmounted, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { apiUrl } from '../../utils/net.js'
import { call, requireLogin, session } from '../../utils/session.js'
import { PROOF_EXT, PROOF_LIMITS, precheckProof, validateCode } from '../../utils/identity.js'
import { EDU_LIMITS, EDU_MASK, blankEdu, eduItem, validateEdu, validateEduEmail, validateEduProof, yearOptions } from '../../utils/education.js'

const Y = new Date().getFullYear()
const starts = yearOptions('start', Y)
const ends = yearOptions('end', Y)
const data = ref({ items: [], degrees: [], kinds: [], max: 5, email_open: false })
const loaded = ref(false)
const err = ref('')
const msg = ref('')
const busy = ref(false)
const form = ref(null)
const editing = ref(null)
const cur = ref(0) // 正在驗證的那條
const way = ref('email')
const email = ref('')
const code = ref('')
const sentTo = ref('')
const masked = ref(false)
const wait = ref(0)
let timer = null
const items = computed(() => data.value.items.map(eduItem))
const toast = (title) => uni.showToast({ title, icon: 'none' })

async function load() {
  try {
    data.value = await call('GET', 'education?script=hans')
    err.value = ''
    if (!loaded.value && !data.value.items.length) edit(null)
    loaded.value = true
  } catch (e) { err.value = e.message }
}

/** 包一層：防重複點擊、顯示錯誤。成功返回結果。 */
async function run(fn) {
  if (busy.value) return null
  busy.value = true
  msg.value = ''
  try { return await fn() } catch (e) { msg.value = e.message; return null } finally { busy.value = false }
}

function edit(x) {
  msg.value = ''
  cur.value = 0
  editing.value = x
  form.value = x ? { school: x.school, major: x.major, degree: x.degree, studying: x.studying, start_year: x.start_year, end_year: x.end_year } : blankEdu(Y)
}
async function save() {
  const c = validateEdu(form.value, Y)
  if (!c.ok) return (msg.value = c.error)
  const id = editing.value && editing.value.id
  const r = await run(() => call(id ? 'PUT' : 'POST', `education${id ? '/' + id : ''}?script=hans`, c.body))
  if (!r) return
  form.value = null
  await load()
}
function open(x) {
  msg.value = email.value = code.value = sentTo.value = ''
  masked.value = false
  way.value = !data.value.email_open || x.files.length ? data.value.kinds[0].code : 'email'
  cur.value = x.id
}
function countdown(sec) {
  wait.value = sec
  clearInterval(timer)
  timer = setInterval(() => { if (--wait.value <= 0) clearInterval(timer) }, 1000)
}
async function send(x) {
  if (wait.value > 0) return
  const c = validateEduEmail(email.value)
  if (!c.ok) return (msg.value = c.error)
  const r = await run(() => call('POST', `education/${x.id}/email/send?script=hans`, { email: c.email }))
  if (!r) return
  sentTo.value = r.domain
  code.value = ''
  countdown(r.resend_in)
}
async function verify(x) {
  const c = validateCode(code.value)
  if (!c.ok) return (msg.value = c.error)
  if (!await run(() => call('POST', `education/${x.id}/email/verify?script=hans`, { email: email.value, code: c.code }))) return
  cur.value = 0
  uni.showToast({ title: '验证成功', icon: 'success' })
  await load()
}

/** 選一張截圖上傳到草稿。 */
function pick(x) {
  if (busy.value) return
  uni.chooseImage({ count: 1, extension: PROOF_EXT, success: (res) => {
    const f = res.tempFiles && res.tempFiles[0]
    const chk = precheckProof(f, x.files.length)
    if (!chk.ok) return (msg.value = chk.msg)
    msg.value = ''
    busy.value = true
    const s = session()
    uni.uploadFile({
      url: apiUrl(`/api/education/${x.id}/proof/files?script=hans`), file: f, filePath: f.path || res.tempFilePaths[0], name: 'file',
      header: s ? { Authorization: `Bearer ${s.token}` } : {},
      success: (r) => {
        let d = null
        try { d = typeof r.data === 'string' ? JSON.parse(r.data) : r.data } catch (e) { d = null }
        if (r.statusCode >= 200 && r.statusCode < 300) return load()
        const det = d && d.detail
        msg.value = (det && (det.msg || det)) || (r.statusCode === 413 ? '图片太大' : `上传失败（${r.statusCode}）`)
      },
      fail: () => { msg.value = '上传失败，请检查网络' },
      complete: () => { busy.value = false },
    })
  } })
}
async function drop(x, n) {
  if (await run(() => call('DELETE', `education/${x.id}/proof/files/${n}?script=hans`))) await load()
}
async function submit(x) {
  const c = validateEduProof(way.value, x.files.length, masked.value)
  if (!c.ok) return (msg.value = c.error)
  if (!await run(() => call('POST', `education/${x.id}/proof/submit?script=hans`, c.body))) return
  cur.value = 0
  toast('已提交，等待审核')
  await load()
}
const ask = (title, content, fn) => uni.showModal({ title, content, success: async (m) => {
  if (!m.confirm) return
  try { await fn(); cur.value = 0; await load() } catch (e) { toast(e.message) }
} })
const withdraw = (x) => ask('撤回审核', '截图会立即删除，之后可以重新提交。', () => call('DELETE', `education/${x.id}/proof?script=hans`))
const remove = (x) => ask('删除教育背景', '删除后不再显示，验证结果也一起删除。', () => call('DELETE', `education/${x.id}?script=hans`))

onShow(() => { if (requireLogin('/pages/education/index')) load() })
onUnmounted(() => clearInterval(timer))
</script>

<style scoped>
.page { min-height: 100vh; box-sizing: border-box; padding: 16px 16px 40px; background: var(--bg); color: var(--text); display: flex; flex-direction: column; gap: 14px; }
.card { padding: 16px; border-radius: 16px; background: var(--panel); border: 1px solid var(--line); display: flex; flex-direction: column; gap: 12px; }
.top { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; } .h, .nm { font-size: 18px; font-weight: 800; line-height: 1.4; } .nm { min-width: 0; word-break: break-word; }
.tag { flex-shrink: 0; font-size: 12px; font-weight: 700; line-height: 24px; padding: 0 10px; border-radius: 12px; background: var(--tint); color: var(--mut); } .tag.verified { background: var(--gold); color: var(--ink); } .tag.rejected { color: var(--bad); }
.sm { font-size: 13px; color: var(--mut); line-height: 1.6; } .err { color: #ffb199; font-size: 14px; }
.ipt { height: 48px; line-height: 48px; box-sizing: border-box; padding: 0 12px; border: 1px solid var(--line); border-radius: 12px; font-size: 16px; background: var(--bg); color: var(--text); }
.seg { display: flex; flex-wrap: wrap; gap: 8px; } .sb { min-height: 44px; line-height: 44px; padding: 0 14px; border-radius: 12px; border: 1px solid var(--line); font-size: 14px; box-sizing: border-box; } .sb.on { border-color: var(--gold); background: var(--tint); color: var(--link); font-weight: 700; }
.years { display: flex; gap: 10px; } .pk { flex: 1; min-width: 0; } .yr { font-size: 14px; }
.btn { min-height: 48px; display: flex; align-items: center; justify-content: center; border-radius: 14px; background: var(--tint); font-weight: 700; } .off { opacity: .5; }
.row { display: flex; gap: 18px; } .act { min-height: 44px; line-height: 44px; font-size: 14px; color: var(--link); } .del { margin-left: auto; color: var(--mut); }
.thumbs { display: flex; gap: 8px; flex-wrap: wrap; } .thumb { width: 88px; display: flex; flex-direction: column; align-items: center; } .timg { width: 88px; height: 88px; border-radius: 10px; background: var(--bg); }
.add { width: 88px; height: 88px; line-height: 88px; text-align: center; box-sizing: border-box; border: 1px dashed var(--line); border-radius: 10px; font-size: 14px; color: var(--mut); }
.check { display: flex; align-items: center; gap: 10px; min-height: 44px; } .box { width: 22px; height: 22px; line-height: 22px; text-align: center; border: 1px solid var(--mut); border-radius: 6px; font-size: 13px; box-sizing: border-box; } .box.on { background: var(--gold); border-color: var(--gold); color: var(--ink); }
</style>
