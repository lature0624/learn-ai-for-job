<!-- M16 模擬器容器（2026-12-13）：按類型選擇模擬器，統一音效；正式題和訓練場共用。 -->
<template>
  <SimBench v-if="sim === 'bench'" :data="data" :ans="ans" :acts="acts" :measure="measure" :locked="locked" @fx="fx" />
  <SimPoster v-else-if="sim === 'poster'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimLight v-else-if="sim === 'light'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimPcb v-else-if="sim === 'pcb'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimFw v-else-if="sim === 'fw'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimCad v-else-if="sim === 'cad'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimQc v-else-if="sim === 'qc'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimShot v-else-if="sim === 'shot'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimMatte v-else-if="sim === 'matte'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimListing v-else-if="sim === 'listing'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimTone v-else-if="sim === 'tone'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimCaption v-else-if="sim === 'caption'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimStory v-else-if="sim === 'story'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimRecap v-else-if="sim === 'recap'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimRetouch v-else-if="sim === 'retouch'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimDraft v-else-if="sim === 'draft'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimDub v-else-if="sim === 'dub'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimMotor v-else-if="sim === 'motor'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimAifw v-else-if="sim === 'aifw'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimEdge v-else-if="sim === 'edge'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimGauge v-else-if="sim === 'gauge'" :data="data" :ans="ans" :acts="acts" :measure="measure" :locked="locked" @fx="fx" />
  <SimApi v-else-if="sim === 'api'" :data="data" :ans="ans" :measure="measure" :locked="locked" @fx="fx" />
  <SimAgent v-else-if="sim === 'agent'" :data="data" :ans="ans" :measure="measure" :locked="locked" @fx="fx" />
  <SimSwap v-else-if="sim === 'swap'" :data="data" :ans="ans" :measure="measure" :locked="locked" @fx="fx" />
  <SimRack v-else-if="sim === 'rack'" :data="data" :ans="ans" :measure="measure" :locked="locked" @fx="fx" />
  <SimSql v-else-if="sim === 'sql'" :data="data" :ans="ans" :measure="measure" :locked="locked" @fx="fx" />
  <SimDash v-else-if="sim === 'dash'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimAiui v-else-if="sim === 'aiui'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimUi v-else-if="sim === 'ui'" :data="data" :ans="ans" :locked="locked" @fx="fx" />
  <SimTimeline v-else :data="data" :ans="ans" :locked="locked" @fx="fx" />
</template>

<script setup>
import SimBench from './SimBench.vue'
import SimCad from './SimCad.vue'
import SimFw from './SimFw.vue'
import SimLight from './SimLight.vue'
import SimListing from './SimListing.vue'
import SimMatte from './SimMatte.vue'
import SimPcb from './SimPcb.vue'
import SimPoster from './SimPoster.vue'
import SimQc from './SimQc.vue'
import SimShot from './SimShot.vue'
import SimTimeline from './SimTimeline.vue'
import SimTone from './SimTone.vue'
import SimCaption from './SimCaption.vue'
import SimStory from './SimStory.vue'
import SimRecap from './SimRecap.vue'
import SimRetouch from './SimRetouch.vue'
import SimDraft from './SimDraft.vue'
import SimDub from './SimDub.vue'
import SimMotor from './SimMotor.vue'
import SimAifw from './SimAifw.vue'
import SimEdge from './SimEdge.vue'
import SimGauge from './SimGauge.vue'
import SimApi from './SimApi.vue'
import SimAgent from './SimAgent.vue'
import SimSwap from './SimSwap.vue'
import SimRack from './SimRack.vue'
import SimSql from './SimSql.vue'
import SimDash from './SimDash.vue'
import SimAiui from './SimAiui.vue'
import SimUi from './SimUi.vue'
import { store } from '../utils/session.js'
import { loadSfx, playFx } from '../utils/sfx.js'

defineProps({ sim: { type: String, required: true }, data: { type: Object, required: true }, ans: { type: Object, required: true },
  acts: { type: Array, default: () => [] }, measure: { type: Function, default: null }, locked: { type: Boolean, default: false } })
const fx = (name) => playFx(name, loadSfx(store))
</script>
