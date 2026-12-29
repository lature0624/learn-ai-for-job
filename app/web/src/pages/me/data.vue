<!-- 数据说明頁（2026-12-19 M18-4，用戶：其他頁不放解釋性語句，數據說明集中在這裡）：薪資口徑、樣本門檻、匯率、各地份數。
     數據：/api/opp/meta（免登錄）；門檻和匯率都由後端給，改口徑時不會漏改這頁。 -->
<template>
  <view class="page g-wide">
    <LoadFail v-if="err" :fail="err" back="/pages/me/data" @retry="load" />
    <template v-if="d">
      <view class="card">
        <text class="h">薪水怎么算</text>
        <text class="p">来自 {{ d.rows.length }} 个国家和地区的公开招聘，每天采集，最近一次 {{ d.date }}。</text>
        <text class="p">显示的是招聘标价的月薪中位数：取标价范围的中间值，年薪除以 12，时薪乘以 173，再折成人民币。没标薪水的招聘不算。</text>
        <text class="p">同一地区、同一级别里，同一雇主用同一薪水重复发布的招聘只算一份。</text>
        <text class="p">标价少于 {{ d.minCell }} 份的级别不显示；比前一级低的级别也不显示。</text>
        <text class="p">这是招聘标价，不代表你学会后一定拿到。</text>
      </view>
      <view class="card">
        <text class="h">前沿页</text>
        <text class="p">每周一统计近 180 天的公开招聘，看每项技术有多少家雇主提到。「本周新见」是这周第一次达到 5 家雇主的新词；「刚起步」是有雇主在要、但还不到 20 家的。</text>
        <text class="p">采集满 8 周才判断升温。连续 12 周很少有人要的，才列入「快过时」。「工具刚更新」取自官方发布记录，不参与统计。</text>
      </view>
      <view class="card">
        <text class="h">「会 AI」加薪</text>
        <text class="p">同一级别里，要求会用 AI 的岗位和不要求的岗位，月薪中位数相差多少。两边各有至少 {{ d.minPremium }} 份标价，而且相差 5%–100% 才显示。</text>
      </view>
      <view class="card">
        <text class="h">汇率</text>
        <text class="p">按 {{ d.fxDate }} 的参考值折算，1 单位外币合人民币：</text>
        <view class="fx"><view v-for="x in d.fx" :key="x.name" class="fr"><text>{{ x.name }}{{ x.est ? '（估算）' : '' }}</text><text class="b">{{ x.rate }}</text></view></view>
      </view>
      <view class="card">
        <text class="h">各地招聘份数</text>
        <scroll-view scroll-x class="sx">
          <view class="tr th"><text class="c0"></text><text v-for="r in d.routes" :key="r.id" class="c">{{ r.name }}</text></view>
          <view v-for="x in d.rows" :key="x.name" class="tr"><text class="c0">{{ x.name }}</text><text v-for="(n, i) in x.cells" :key="i" class="c">{{ n }}</text></view>
        </scroll-view>
        <text class="p">岗位类别和级别由 AI 按招聘全文判断，可能有少量误判。关卡页的招聘份数按职位名称统计，和这里不同。</text>
      </view>
      <view class="card">
        <text class="h">★、勋章和总榜</text>
        <text class="p">一条路线的基本功全部验证通过得 1 星。技能图上：白是已过 1 题，绿是平台初评，蓝是平台验证，紫是雇主确认。</text>
        <text class="p">总榜按实力分排，实力分是已验证技能的 ★ 之和；同分时先达成的在前，不分国家。每条路线最先通过验证的 100 人得「先驱」称号。</text>
        <text class="p">勋章满 12 个月没有再证明会褪色，★ 和名次不变；再过 1 题就恢复。</text>
      </view>
      <view class="card">
        <text class="h">XP、积分和练习</text>
        <text class="p">XP 记录努力，只增不减，不计入总榜。每周挑战按本周 XP 排，每条路线分开算。</text>
        <text class="p">积分来自同行评审、帮扶成功、每月挑战，以及你推荐的视频被点赞或收藏。免费测试次数用完后，可以在关卡页用积分兑换。</text>
        <text class="p">训练场和练习题不计入验证、勋章和总榜，也不占测试次数。</text>
        <text class="p">同组过或有过帮扶关系的人，不会互相评审作品。</text>
      </view>
    </template>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import LoadFail from '../../components/LoadFail.vue'
import { call } from '../../utils/session.js'
import { loadFail } from '../../utils/auth.js'
import { dataView } from '../../utils/hero.js'

const d = ref(null)
const err = ref(null)

async function load() {
  try {
    d.value = dataView(await call('GET', 'opp/meta'))
    err.value = null
  } catch (e) { err.value = loadFail(e) }
}
onLoad(load)
</script>

<style scoped>
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding: 1px 0 32px; box-sizing: border-box; }
.card { margin: 14px 16px 0; padding: 16px; border-radius: 16px; background: var(--panel); border: 1px solid var(--line); display: flex; flex-direction: column; gap: 10px; }
.h { font-size: 18px; font-weight: 800; color: var(--gold); } .p { font-size: 14px; line-height: 1.7; }
.fx { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 20px; } .fr { display: flex; justify-content: space-between; gap: 6px; font-size: 13px; } .b { font-weight: 700; }
.sx { width: 100%; } .tr { display: flex; width: 560px; padding: 8px 0; border-bottom: 1px solid var(--line); font-size: 13px; } .th { color: var(--mut); font-size: 12px; } .c0 { width: 80px; flex-shrink: 0; } .c { flex: 1; text-align: right; padding-left: 6px; }
</style>
