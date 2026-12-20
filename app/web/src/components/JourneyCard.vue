<!-- M16 考後路徑（2026-12-13，用戶：每次考試後看到目前技能樹成就和距離目標的剩餘路徑）：
     目標進度條從考前走到考後、技能星圖（標出剛考完的技能）、剩餘關卡順序、下一步按鈕。
     M18-5（2026-12-20）：去掉說明句，刪掉已無頁面使用的 route 模式。
     數據：/api/test/attempts/{id}/journey。 -->
<template>
  <view v-if="err" class="jn"><text class="s">技能路径加载失败：{{ err }}</text><text class="lk" @click="load">重试</text></view>
  <view v-else-if="v" class="jn">
    <text class="h">距离目标</text>
    <text class="goal">🏁 {{ v.goalName }}</text>
    <view class="bar"><view class="fill" :style="{ width: w + '%' }"></view><view class="me" :style="{ left: w + '%' }">🧗</view><text class="flag">🏁</text></view>
    <view class="nums">
      <view><text class="n">{{ v.pct }}%</text><text class="s">完成{{ v.gain ? ` +${v.gain} 题` : '' }}</text></view>
      <view><text class="n">{{ v.doneSkills }}</text><text class="s">技能达标</text></view>
      <view><text class="n">{{ v.left }}</text><text class="s">还差题数</text></view>
    </view>

    <text class="h top">我的技能树 · 已点亮 {{ v.map.litCount }} / {{ v.map.total }}</text>
    <StarMap :map="v.map" :current="v.current" :flash="v.gain ? [v.current] : []" @tap="(n) => open(n.code)" />

    <template v-if="v.steps.length">
      <text class="h top">剩余路径</text>
      <view v-for="s in v.steps" :key="s.code" :class="['step', { first: s.no === 1, lock: s.locked }]" @click="open(s.code)">
        <view class="no">{{ s.locked ? '🔒' : s.no }}</view>
        <view class="bd"><text class="nm">{{ s.name }}</text><text class="s">{{ s.sub }}</text></view>
        <text class="go">›</text>
      </view>
      <text v-if="v.more" class="lk" @click="expand = true">展开其余 {{ v.more }} 关</text>
    </template>

    <view v-if="v.next" class="cta" @click="goNext"><text>{{ v.next.label }}</text><text v-if="v.next.sub" class="cs">{{ v.next.sub }}</text></view>
    <view v-if="arena" class="cta ghost" @click="goArena">去训练场练手</view>
  </view>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import StarMap from './StarMap.vue'
import { call } from '../utils/session.js'
import { journeyView } from '../utils/journey.js'
import { testPageUrl } from '../utils/test.js'
import { ARENA_OF, arenaUrl } from '../utils/sim.js'
import { browserEnv, shouldAnimate } from '../utils/sfx.js'

const props = defineProps({ attemptId: { type: Number, required: true }, region: { type: String, default: 'mainland' } })
const raw = ref(null)
const err = ref('')
const expand = ref(false)
const w = ref(0)
const v = computed(() => journeyView(raw.value, expand.value))
const arena = computed(() => v.value && ARENA_OF[v.value.current])
let tm = null

async function load() {
  err.value = ''
  try {
    raw.value = await call('GET', `test/attempts/${props.attemptId}/journey?region=${props.region}&script=hans`)
    const p = raw.value.progress
    const still = !shouldAnimate(browserEnv())
    w.value = still ? p.pct : p.pct_before
    if (!still) tm = setTimeout(() => { w.value = p.pct }, 700) // 先停在考前位置，再走到考後
  } catch (e) { err.value = e.message }
}
watch(() => [props.attemptId, props.region], load, { immediate: true })
onBeforeUnmount(() => tm && clearTimeout(tm))

function open(code) { uni.navigateTo({ url: `/pages/skills/detail?code=${encodeURIComponent(code)}&region=${props.region}` }) }
function goNext() {
  const n = v.value.next
  if (n.action === 'test') uni.redirectTo({ url: testPageUrl(n.code, props.region) })
  else open(n.code)
}
function goArena() { uni.navigateTo({ url: arenaUrl(arena.value) }) }
</script>

<style scoped>
.jn { margin: 12px 16px 0; padding: 16px; border-radius: 16px; background: #141b2d; color: #e8ecf5; display: flex; flex-direction: column; gap: 8px; }
.h { font-size: 16px; font-weight: 700; } .h.top { margin-top: 14px; } .goal { font-size: 14px; color: #ffd166; }
.s { font-size: 12px; line-height: 1.6; color: #a9b5cd; } .lk { font-size: 13px; color: #8cc2ff; min-height: 36px; line-height: 36px; text-align: center; }
.bar { position: relative; height: 12px; margin: 24px 22px 6px 0; border-radius: 6px; background: #2a3349; }
.fill { height: 100%; border-radius: 6px; background: linear-gradient(90deg, #3ccf6e, #ffd166); transition: width 1.2s ease-out; }
.me { position: absolute; top: -24px; margin-left: -10px; font-size: 20px; transition: left 1.2s ease-out; } .flag { position: absolute; right: -22px; top: -6px; font-size: 18px; }
.nums { display: flex; justify-content: space-between; gap: 8px; } .nums view { flex: 1; display: flex; flex-direction: column; } .n { font-size: 20px; font-weight: 800; }
.step { position: relative; display: flex; align-items: center; gap: 12px; padding: 10px 0 10px; min-height: 44px; }
.step::before { content: ''; position: absolute; left: 15px; top: -8px; height: 18px; border-left: 2px dashed #4a5672; } .step.first::before { display: none; }
.no { width: 32px; height: 32px; border-radius: 50%; background: #2a3349; display: flex; align-items: center; justify-content: center; font-size: 13px; font-weight: 700; flex-shrink: 0; z-index: 1; }
.step.first .no { background: #ffd166; color: #1a1f26; box-shadow: 0 0 0 5px rgba(255,209,102,.2); } .step.lock { opacity: .65; }
.bd { flex: 1; display: flex; flex-direction: column; } .nm { font-size: 14px; font-weight: 600; } .go { color: #7d89a3; font-size: 20px; }
.cta { margin-top: 6px; min-height: 48px; padding: 6px 12px; border-radius: 14px; background: #ffd166; color: #1a1f26; font-size: 15px; font-weight: 700; display: flex; flex-direction: column; align-items: center; justify-content: center; box-sizing: border-box; }
.cs { font-size: 12px; font-weight: 400; } .cta.ghost { background: transparent; color: #ffd166; border: 1px solid #ffd166; }
</style>
