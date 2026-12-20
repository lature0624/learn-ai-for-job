<!-- 工作身份驗證頁（2026-12-02 M8-7，PRD 4.9 F-IDV）：我的工作身份列表（刪除）、公司郵箱驗證碼（填公司、崗位、郵箱 → 發碼 → 填碼）。
     M8-8（2026-12-02）社保／強積金：逐張上傳打碼截圖（草稿）→ 填公司、崗位、類型、勾選已打碼 → 提交等管理員確認。
     M8-9（2026-12-02）作品主頁：選平台、填主頁地址 → 得到驗證碼放到簡介 → 核對（抓不到可申請人工核對）。
     數據：POST /api/identity/portfolio、/api/identity/portfolio/{id}/check|manual；/api/identity、POST /api/identity/email/send|verify、DELETE /api/identity/{id}、
     POST /api/identity/proof/files、DELETE /api/identity/proof/files/{n}、POST /api/identity/proof/submit。 -->
<template>
  <view class="page">
    <text class="notice">{{ IDV_NOTICE }}</text>
    <view class="card" @click="goEdu"><view class="row"><text class="sub">在校或已毕业？验证教育背景</text><text class="act blue">去填写 ›</text></view></view>
    <text v-if="err" class="notice err">{{ err }}</text>

    <view v-for="w in list" :key="w.id" class="item">
      <text class="title">{{ w.label }}</text>
      <view class="row">
        <text :class="['meta', { warn: w.status === 'rejected' }]">{{ w.meta }}</text>
        <text class="act" @click="remove(w)">{{ w.status === 'pending' ? '撤回' : '删除' }}</text>
      </view>
    </view>
    <text v-if="loaded && !list.length" class="notice">还没有验证过工作身份。</text>

    <view class="card">
      <text class="sub">公司邮箱验证</text>
      <text v-if="loaded && !methods.email" class="small">暂未开放</text>
      <template v-else>
        <input v-model="form.company" class="ipt" placeholder="公司名称（如 示例科技有限公司）" :maxlength="IDV_LIMITS.companyMax" />
        <input v-model="form.title" class="ipt" placeholder="岗位（如 视觉设计师）" :maxlength="IDV_LIMITS.titleMax" />
        <input v-model="form.email" class="ipt" placeholder="公司邮箱" :maxlength="200" />
        <view v-if="sentTo" class="coderow">
          <input v-model="code" class="ipt grow" type="number" placeholder="6 位验证码" :maxlength="6" />
          <view :class="['btn', { off: busy }]" @click="doVerify">验证</view>
        </view>
        <text v-if="sentTo" class="small">验证码已发到 @{{ sentTo }} 的邮箱，{{ IDV_LIMITS.codeMinutes }} 分钟内有效；没收到请查看垃圾邮件。</text>
        <text v-if="formErr" class="err-t">{{ formErr }}</text>
        <view :class="['btn', 'ghost', { off: busy || wait > 0 }]" @click="doSend">{{ wait > 0 ? `${wait} 秒后可重发` : sentTo ? '重新发送' : '发送验证码' }}</view>
      </template>
    </view>
    <view class="card">
      <text class="sub">社保／强积金记录验证</text>
      <text class="small">{{ PROOF_NOTICE }}</text>
      <input v-model="pf.company" class="ipt" placeholder="公司名称（与缴费单位一致）" :maxlength="IDV_LIMITS.companyMax" />
      <input v-model="pf.title" class="ipt" placeholder="岗位（如 视觉设计师）" :maxlength="IDV_LIMITS.titleMax" />
      <view class="kinds">
        <view v-for="k in PROOF_KINDS" :key="k.code" :class="['kind', { on: pf.kind === k.code }]" @click="pf.kind = k.code">{{ k.name }}</view>
      </view>
      <view class="thumbs">
        <view v-for="f in draftFiles" :key="f.url" class="thumb">
          <image :src="f.url" mode="aspectFit" class="timg" />
          <text class="act" @click="removeShot(f.n)">删除</text>
        </view>
        <view v-if="draftFiles.length < PROOF_LIMITS.maxFiles" :class="['add', { off: busy }]" @click="addShot">＋ 截图</view>
      </view>
      <view class="check" @click="pf.masked = !pf.masked">
        <text :class="['box', { on: pf.masked }]">{{ pf.masked ? '✓' : '' }}</text>
        <text class="small">我已打码身份证号、账号、手机号、住址和金额</text>
      </view>
      <text v-if="pfErr" class="err-t">{{ pfErr }}</text>
      <view :class="['btn', { off: busy }]" @click="submitProof">提交审核</view>
    </view>
    <view class="card">
      <text class="sub">作品主页验证</text>
      <text class="small">{{ PORTFOLIO_NOTICE }}</text>
      <template v-if="pfCur">
        <text class="small">{{ pfCur.platform_name }} · {{ pfCur.profile_url }}（{{ pfCur.stage_name }}）</text>
        <view class="coderow">
          <text class="code">{{ pfCur.code }}</text>
          <text class="act blue" @click="copyCode">复制</text>
        </view>
        <template v-if="pfCur.stage === 'waiting'">
          <text class="small">把上面的验证码加到主页简介并保存，再点「核对」。验证码 {{ pfLimits.code_days || 7 }} 天内有效，已核对 {{ pfCur.checks }}/{{ pfCur.max_checks }} 次。</text>
          <text v-if="pvMsg" :class="pvOk ? 'small' : 'err-t'">{{ pvMsg }}</text>
          <view :class="['btn', { off: busy }]" @click="checkPf">{{ busy ? '核对中…' : '核对' }}</view>
          <view v-if="pfCur.can_manual" :class="['btn', 'ghost', { off: busy }]" @click="manualPf">申请人工核对</view>
        </template>
        <text v-else class="small">已申请人工核对，管理员会打开你的主页查看简介，{{ pfLimits.manual_days || 30 }} 天内出结果；结果出来前请保留简介里的验证码。</text>
      </template>
      <template v-else>
        <view class="kinds wrap">
          <view v-for="p in PORTFOLIO_PLATFORMS" :key="p.code" :class="['kind', { on: pv.platform === p.code }]" @click="pv.platform = p.code">{{ p.name }}</view>
        </view>
        <input v-model="pv.url" class="ipt" :placeholder="pvExample" :maxlength="300" />
        <input v-model="pv.company" class="ipt" placeholder="公司／工作室（也可填 自由职业）" :maxlength="IDV_LIMITS.companyMax" />
        <input v-model="pv.title" class="ipt" placeholder="岗位（如 插画师）" :maxlength="IDV_LIMITS.titleMax" />
        <text v-if="pvMsg" class="err-t">{{ pvMsg }}</text>
        <view :class="['btn', { off: busy }]" @click="startPf">获取验证码</view>
      </template>
    </view>
  </view>
</template>

<script setup>
import { absData, apiUrl } from '../../utils/net.js'
import { computed, onUnmounted, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { call, requireLogin, session } from '../../utils/session.js'
import { IDV_LIMITS, IDV_NOTICE, PORTFOLIO_NOTICE, PORTFOLIO_PLATFORMS, PROOF_EXT, PROOF_KINDS, PROOF_LIMITS, PROOF_NOTICE, idvItem, precheckProof, validateCode,
  portfolioResultMsg, validatePortfolio, validateProof, validateSend } from '../../utils/identity.js'

/** M19-13：從個人資料的某條經歷過來時帶上公司和崗位，驗證後才對得上。 */
onLoad((q) => {
  const get = (k) => { try { return decodeURIComponent((q && q[k]) || '') } catch (e) { return '' } }
  for (const f of [form, pf]) Object.assign(f.value, { company: get('company'), title: get('title') })
})

const data = ref({ items: [], methods: {} })
const loaded = ref(false)
const err = ref('')
const form = ref({ company: '', title: '', email: '' })
const code = ref('')
const sentTo = ref('')
const formErr = ref('')
const busy = ref(false)
const wait = ref(0)
let timer = null
const pf = ref({ company: '', title: '', kind: 'cn_social', masked: false })
const pfErr = ref('')
const draftFiles = computed(() => ((data.value.proof || {}).draft || {}).files || [])

const pv = ref({ platform: 'zcool', url: '', company: '', title: '' })
const pvMsg = ref('')
const pvOk = ref(false)
const pfCur = computed(() => (data.value.portfolio || {}).current || null)
const pfLimits = computed(() => (data.value.portfolio || {}).limits || {})
const pvExample = computed(() => '主页地址，如 ' + (PORTFOLIO_PLATFORMS.find((p) => p.code === pv.value.platform) || {}).example)

const list = computed(() => data.value.items.map(idvItem))
const methods = computed(() => data.value.methods || {})

async function load() {
  try {
    data.value = await call('GET', 'identity?script=hans')
    err.value = ''
  } catch (e) {
    err.value = e.message
  } finally {
    loaded.value = true
  }
}

function countdown(sec) {
  wait.value = sec
  clearInterval(timer)
  timer = setInterval(() => { if (--wait.value <= 0) clearInterval(timer) }, 1000)
}

async function doSend() {
  if (busy.value || wait.value > 0) return
  const chk = validateSend(form.value)
  if (!chk.ok) return (formErr.value = chk.error)
  busy.value = true
  formErr.value = ''
  try {
    const r = await call('POST', 'identity/email/send?script=hans', chk.body)
    sentTo.value = r.domain
    code.value = ''
    countdown(r.resend_in)
  } catch (e) {
    formErr.value = e.message
  } finally {
    busy.value = false
  }
}

async function doVerify() {
  if (busy.value) return
  const chk = validateCode(code.value)
  if (!chk.ok) return (formErr.value = chk.error)
  busy.value = true
  formErr.value = ''
  try {
    await call('POST', 'identity/email/verify?script=hans', { email: form.value.email, code: chk.code })
    uni.showToast({ title: '验证成功', icon: 'success' })
    form.value = { company: '', title: '', email: '' }
    code.value = ''
    sentTo.value = ''
    await load()
  } catch (e) {
    formErr.value = e.message
  } finally {
    busy.value = false
  }
}

function remove(w) {
  uni.showModal({
    title: '删除工作身份', content: '删除后资料页不再显示；之后可以重新验证。',
    success: async (m) => {
      if (!m.confirm) return
      try {
        await call('DELETE', `identity/${w.id}?script=hans`)
        await load()
      } catch (e) {
        uni.showToast({ title: e.message, icon: 'none' })
      }
    },
  })
}

/** 選一張截圖上傳到草稿（後端重新編碼去掉定位等信息）。 */
function addShot() {
  if (busy.value) return
  uni.chooseImage({
    count: 1, extension: PROOF_EXT,
    success: (res) => {
      const f = res.tempFiles && res.tempFiles[0]
      const chk = precheckProof(f, draftFiles.value.length)
      if (!chk.ok) return (pfErr.value = chk.msg)
      pfErr.value = ''
      busy.value = true
      const s = session()
      uni.uploadFile({
        // H5 的 uploadFile 需同時傳 file 和 filePath
        url: apiUrl('/api/identity/proof/files?script=hans'), file: f, filePath: f.path || res.tempFilePaths[0], name: 'file',
        header: s ? { Authorization: `Bearer ${s.token}` } : {},
        success: (r) => {
          let d = null
          try { d = absData(typeof r.data === 'string' ? JSON.parse(r.data) : r.data) } catch (e) { d = null }
          if (r.statusCode >= 200 && r.statusCode < 300 && d && d.draft) {
            data.value = { ...data.value, proof: { ...(data.value.proof || {}), draft: d.draft } }
          } else {
            const det = d && d.detail
            pfErr.value = (det && (det.msg || det)) || (r.statusCode === 413 ? '图片太大' : `上传失败（${r.statusCode}）`)
          }
        },
        fail: () => { pfErr.value = '上传失败，请检查网络' },
        complete: () => { busy.value = false },
      })
    },
  })
}

async function removeShot(n) {
  if (busy.value) return
  busy.value = true
  try {
    const r = await call('DELETE', `identity/proof/files/${n}?script=hans`)
    data.value = { ...data.value, proof: { ...(data.value.proof || {}), draft: r.draft } }
  } catch (e) {
    pfErr.value = e.message
  } finally {
    busy.value = false
  }
}

async function submitProof() {
  if (busy.value) return
  const chk = validateProof(pf.value, draftFiles.value.length)
  if (!chk.ok) return (pfErr.value = chk.error)
  busy.value = true
  pfErr.value = ''
  try {
    await call('POST', 'identity/proof/submit?script=hans', chk.body)
    uni.showToast({ title: '已提交，等待审核', icon: 'none' })
    pf.value = { company: '', title: '', kind: 'cn_social', masked: false }
    await load()
  } catch (e) {
    pfErr.value = e.message
  } finally {
    busy.value = false
  }
}

function setPfCur(c) {
  data.value = { ...data.value, portfolio: { ...(data.value.portfolio || {}), current: c } }
}

/** 發起作品主頁驗證，拿到驗證碼。 */
async function startPf() {
  if (busy.value) return
  const chk = validatePortfolio(pv.value)
  pvOk.value = false
  if (!chk.ok) return (pvMsg.value = chk.error)
  busy.value = true
  pvMsg.value = ''
  try {
    await call('POST', 'identity/portfolio?script=hans', chk.body)
    pv.value = { platform: 'zcool', url: '', company: '', title: '' }
    await load()
  } catch (e) {
    pvMsg.value = e.message
  } finally {
    busy.value = false
  }
}

/** 核對一次：服務端抓主頁找驗證碼。 */
async function checkPf() {
  if (busy.value || !pfCur.value) return
  busy.value = true
  pvMsg.value = ''
  try {
    const r = await call('POST', `identity/portfolio/${pfCur.value.id}/check?script=hans`)
    pvOk.value = r.result === 'found'
    if (r.result === 'found') {
      uni.showToast({ title: '验证成功', icon: 'success' })
      await load()
    } else {
      pvMsg.value = portfolioResultMsg(r.result)
      setPfCur(r.check)
    }
  } catch (e) {
    pvMsg.value = e.message
  } finally {
    busy.value = false
  }
}

async function manualPf() {
  if (busy.value || !pfCur.value) return
  busy.value = true
  try {
    const r = await call('POST', `identity/portfolio/${pfCur.value.id}/manual?script=hans`)
    pvMsg.value = ''
    setPfCur(r.check)
  } catch (e) {
    pvMsg.value = e.message
  } finally {
    busy.value = false
  }
}

function copyCode() {
  if (pfCur.value) uni.setClipboardData({ data: pfCur.value.code })
}

const goEdu = () => uni.navigateTo({ url: '/pages/education/index' })

onShow(() => {
  if (!requireLogin('/pages/identity/index')) return
  load()
})
onUnmounted(() => clearInterval(timer))
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding: 10px 0 32px; }
.notice { display: block; margin: 8px 16px 0; font-size: 12px; color: var(--mut); line-height: 1.6; }
.notice.err, .err-t { color: var(--bad); font-size: 12px; }
.card { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 8px; }
.item { margin: 8px 16px 0; padding: 12px 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 4px; }
.row, .coderow { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.title { font-size: 14px; font-weight: 600; line-height: 1.5; }
.sub { font-size: 14px; font-weight: 600; }
.meta, .small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.act { font-size: 12px; color: var(--bad); flex-shrink: 0; }
.ipt { height: 40px; padding: 0 10px; border: 1px solid var(--line); border-radius: 8px; font-size: 14px; background: var(--panel); }
.grow { flex: 1; }
.btn { height: 40px; line-height: 40px; text-align: center; padding: 0 16px; border-radius: 8px; background: var(--gold); color: var(--ink); font-size: 14px; }
.btn.ghost { background: var(--panel); color: var(--link); border: 1px solid var(--gold); }
.btn.off { opacity: 0.5; }
.meta.warn { color: var(--bad); }
.kinds { display: flex; gap: 8px; }
.kind { flex: 1; text-align: center; padding: 8px 4px; border: 1px solid var(--line); border-radius: 8px; font-size: 13px; }
.kind.on { border-color: var(--gold); color: var(--link); background: var(--tint); }
.thumbs { display: flex; gap: 8px; flex-wrap: wrap; }
.thumb { width: 88px; display: flex; flex-direction: column; align-items: center; gap: 2px; }
.timg { width: 88px; height: 88px; background: #f0efea; border-radius: 6px; }
.add { width: 88px; height: 88px; line-height: 88px; text-align: center; border: 1px dashed var(--line); border-radius: 6px; font-size: 13px; color: var(--mut); }
.add.off { opacity: 0.5; }
.check { display: flex; align-items: center; gap: 8px; }
.box { width: 18px; height: 18px; line-height: 18px; text-align: center; border: 1px solid #8a8f98; border-radius: 4px; font-size: 12px; color: #fff; }
.kinds.wrap { flex-wrap: wrap; }
.kinds.wrap .kind { flex: 0 0 auto; padding: 8px 12px; }
.code { font-size: 22px; font-weight: 700; letter-spacing: 2px; font-family: monospace; color: var(--link); }
.act.blue { color: var(--link); }
.box.on { background: var(--gold); border-color: var(--gold); }
</style>
