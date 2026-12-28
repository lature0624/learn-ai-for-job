<!-- 微驗證找錯題作答頁（2026-12-01 M3-2d，按原型 ⑥）：開題／續做、倒計時、逐項看圖或看鏡頭、點擊圈點並選問題類型、
     提交本項（不可返回）、提前交卷、超時作廢提示、交卷後結果頁（M3-4：評分、漏掉的問題和原因、誤報、弱項與學習方向、
     下一題可做時間、狀態階梯）。帶 attempt 參數時只讀取該次記錄（技能詳情「上次结果」）。
     接口：/api/test/start、/api/test/attempts/{id}、…/items/{no}、…/finish（均需登錄，script=hans 簡體）。
     M4-1b（2026-12-01）寫提示詞題：看簡報 → 寫提示詞題內出圖（額度、切題判斷、輪詢、帶水印、長按不可下載）→
     選定 1 張＋填最終提示詞交卷（…/generations、…/submit-prompt）；結果顯示機器檢查和「待 AI 评分」。
     M4-3c（2026-12-01）作品題題內生成面板（圖片／視頻切換、存為成品、生成算過程證據）。
     M4-3b（2026-12-01）作品驗證題（qtype=work_brief）：簡報、成品清單逐項上傳並對應、過程文件和生成記錄、制作說明和鏈接
     （改動 2 秒後自動保存草稿）、48 小時倒計時、公開評分表、交卷前檢查、交卷（…/uploads、…/draft、…/submit-work）。
     M6-6（2026-12-02）結果頁：同行評審未通過可申訴一次（…/appeal）、停在平台初評時標「待同行」。
     M11-5（c）（2026-12-06）固件題（qtype=firmware）：題面、Arduino 代碼編輯（3 秒自動保存草稿 …/fw-draft）、
     試運行公開樣例（…/fw-run，限次，回顯編譯錯誤和串口輸出）、交卷判分（…/fw-submit，只能 1 次）、判分中輪詢、結果頁逐組結果。
     M11-6（d）（2026-12-06）H3 規格題（qtype=hwfile）：本次規格題面、PCB 題下載初始工程（…/hw-starter）、上傳 STEP／.kicad_pcb
     （POST …/hw-file，可覆蓋）、交卷入隊（…/hw-submit，只能 1 次）、判分中輪詢、結果頁逐項檢查。
     M11-7（b）（2026-12-07）實物現場題（qtype=live_task）：本次任務、挑戰碼大字、錄像要求、上傳 1 段視頻（…/uploads）、
     讀數（沿用作品題草稿 …/draft 自動保存）、選填讀數照片、公開評審表、交卷前檢查、交卷（…/submit-work）。 -->
<template>
  <view :class="['page', { exam: inExam }]" :style="inExam ? sceneStyle(sceneOf(a.skill_code)) + `;--t:${timePct}%` : ''">
    <view v-if="error && !a" class="card err">
      <text>{{ error }}</text>
      <view class="btn ghost" @click="back">返回技能</view>
    </view>
    <view v-else-if="!a" class="hint">正在准备题目…</view>

    <!-- 作答中：作品驗證題（M4-3b） -->
    <template v-else-if="a.status === 'active' && a.qtype === 'work_brief'">
      <view class="bar">
        <text class="prog">作品验证 · {{ saveLabel }}</text>
        <text :class="['clock', { warn: left <= 3600 }]">{{ longClock }}</text>
      </view>
      <view v-if="a.needs_desktop" class="card tip"><text class="small">这项技能建议用电脑完成和上传。48 小时内可分多次完成，内容自动保存。</text></view>
      <view class="card">
        <text class="h1">{{ a.title }}</text>
        <CitedSource :a="a.attribution" />
        <text class="stem">{{ a.stem }}</text>
        <template v-if="a.brief">
          <view v-if="a.brief.brand" class="kv"><text>品牌与调性</text><text class="val">{{ a.brief.brand }}</text></view>
          <view v-if="a.brief.audience" class="kv"><text>目标人群</text><text class="val">{{ a.brief.audience }}</text></view>
          <view v-if="a.brief.goal" class="kv"><text>目标</text><text class="val">{{ a.brief.goal }}</text></view>
          <text v-if="(a.brief.must_have || []).length" class="li">必须有：{{ a.brief.must_have.join('；') }}</text>
          <text v-if="(a.brief.must_not || []).length" class="li">不能有：{{ a.brief.must_not.join('；') }}</text>
        </template>
        <text class="small ai-ok">{{ aiPolicy }}</text>
      </view>
      <WorkAi :a="a" :used="ws.ai_n || 0" :locked="busy || left <= 0" @use="takeAi" @work="onWork" />
      <GatewayCard :attempt-id="a.id" :status="a.status" />

      <view class="card">
        <text class="h2">成品清单（{{ dv.length }} 项）</text>
        <view v-for="d in dv" :key="d.no" class="sub deliv">
          <view class="row"><text class="li">{{ d.no }}. {{ d.name }}（{{ d.kind }}）</text><text :class="['ok', { on: d.files.length }]">{{ d.files.length ? '✓' : '待上传' }}</text></view>
          <text class="small">{{ d.spec }}</text>
          <view v-for="f in d.files" :key="f.id" :class="['file', { vid: f.media === 'video' }]">
            <image v-if="f.media === 'image' && f.url" class="thumb" :src="f.url" mode="aspectFill" @click="look(f)" />
            <text class="small fname">{{ f.name }} · {{ f.width }}×{{ f.height }}{{ f.media === 'video' ? ` · ${Math.round(f.duration_sec)} 秒` : '' }} · {{ fmtSize(f.size_bytes) }}</text>
            <text class="del" @click="unpick(d.no, f.id)">移出</text>
            <video v-if="f.media === 'video' && f.url" class="gimg" :src="f.url" controls />
          </view>
          <view v-if="d.options.length" class="chips">
            <view v-for="f in d.options" :key="f.id" class="chip" @click="pickFile(d.no, f.id)">用 {{ f.name }}</view>
          </view>
          <view :class="['btn', 'ghost', 'sm', { off: busy }]" @click="upload('final', d.no, d.media)">上传{{ d.kind }}</view>
        </view>
      </view>

      <!-- M4-3c 題內生成：出圖／生視頻（作品題額度圖 8、視頻 4），可存為成品；有已完成的生成即算過程證據 -->
      <view v-if="wGenKinds.length" class="card">
        <view class="row"><text class="h2">题内生成</text><text class="small">{{ usageText }}</text></view>
        <view v-if="wGenKinds.length > 1" class="chips">
          <view v-for="k in wGenKinds" :key="k.kind" :class="['chip', { on: genKind === k.kind }]" @click="genKind = k.kind">{{ k.name }}</view>
        </view>
        <textarea v-model="draft" class="ta" maxlength="1000" placeholder="写给 AI 的提示词：主体、场景、风格、构图、色彩、限制…" />
        <view :class="['btn', 'primary', 'sm', { off: !genOk.ok || busy || left <= 0 }]" @click="generate">{{ genOk.ok ? (genKind === 'video' ? '生成视频（480p 5 秒）' : '生成图片') : genOk.why }}</view>
        <text class="small">生成结果带「Transkill 测试」水印，只用于本题；提示词与本题无关会被拒绝（不计额度）。生成过程会作为过程证据。</text>
        <view v-for="g in genList" :key="g.id" class="gen">
          <image v-if="g.url && g.kind === 'image'" class="gimg" :src="g.url" mode="widthFix" :show-menu-by-longpress="false" @longpress.prevent />
          <video v-else-if="g.url" class="gimg" :src="g.url" controls :show-fullscreen-btn="false" />
          <text class="small">{{ g.kind === 'video' ? '视频' : '图片' }} · {{ g.prompt }}</text>
          <text v-if="g.note" class="small err-t">{{ g.note }}</text>
          <text v-if="g.selectable && savedGens.has(g.id)" class="pick">✓ 已存为成品</text>
          <text v-else-if="g.selectable" :class="['pick', { off: busy }]" @click="saveGen(g)">存为成品</text>
        </view>
      </view>

      <view class="card">
        <text class="h2">过程证据</text>
        <text v-for="(p, i) in a.process_required || []" :key="i" class="li">· {{ p }}</text>
        <view v-for="f in procFiles" :key="f.id" class="file">
          <image v-if="f.media === 'image' && f.url" class="thumb" :src="f.url" mode="aspectFill" />
          <text class="small fname">{{ f.name }} · {{ fmtSize(f.size_bytes) }}</text>
          <text class="del" @click="removeFile(f)">删除</text>
        </view>
        <view :class="['btn', 'ghost', 'sm', { off: busy }]" @click="upload('process')">上传过程文件</view>
        <text class="small">生成记录（提示词、参数、迭代过程；没有过程文件时至少写 {{ noteMin }} 字）</text>
        <textarea v-model="ws.record" class="ta" maxlength="5000" placeholder="例如：第 1 张用 XX 工具，提示词……，参数……；第 2 版改了……因为……" />
      </view>

      <view class="card">
        <text class="h2">制作说明</text>
        <textarea v-model="ws.note" class="ta" maxlength="3000" :placeholder="`说明思路、用了哪些工具、怎么取舍（不少于 ${noteMin} 字）`" />
        <text class="small">作品链接（选填，每行 1 条，最多 5 条，http:// 或 https:// 开头）</text>
        <textarea v-model="ws.linksText" class="ta short" maxlength="1600" placeholder="https://…" />
        <text v-if="linkErr" class="small err-t">{{ linkErr }}</text>
      </view>

      <view class="card">
        <view class="row"><text class="h2">已上传文件</text><text class="small">{{ usage }}</text></view>
        <view v-for="f in unusedFinals" :key="f.id" class="file">
          <text class="small fname">{{ f.name }} · 成品（未放入清单）· {{ fmtSize(f.size_bytes) }}</text>
          <text class="del" @click="removeFile(f)">删除</text>
        </view>
        <text v-if="upPct >= 0" class="small">正在上传 {{ upPct }}%…</text>
        <text class="small">成品：JPG／PNG／WEBP ≤10MB，MP4／MOV ≤50MB；过程文件另收 PDF ≤10MB、TXT／MD ≤1MB、PSD／ZIP ≤50MB（剪映工程请打包 ZIP）。</text>
      </view>

      <view v-if="(a.rubric || []).length" class="card">
        <text class="h2">评分表（公开）</text>
        <text v-for="(x, i) in a.rubric" :key="i" class="li">{{ i + 1 }}. {{ x }}</text>
      </view>

      <view class="card">
        <text class="h2">交卷前检查</text>
        <view v-for="c in check.checks" :key="c.name" class="kv"><text>{{ c.name }}</text><text>{{ c.ok ? '✓' : '✗' }}</text></view>
      </view>
      <text v-if="error" class="small err-t pad">{{ error }}</text>
      <view class="actions">
        <view :class="['btn', 'primary', { off: busy || left <= 0 }]" @click="submitWork">交卷（交卷后不能修改）</view>
      </view>
    </template>

    <!-- 作答中：實物現場題（M11-7b：本次任務、挑戰碼、錄像要求、1 段連續視頻、讀數） -->
    <template v-else-if="a.status === 'active' && a.qtype === 'live_task' && lv">
      <view class="bar">
        <text class="prog">{{ lv.soft ? '上机题' : '现场题' }} · {{ saveLabel }}</text>
        <text :class="['clock', { warn: left <= 600 }]">{{ longClock }}</text>
      </view>
      <view class="card">
        <text class="h1">{{ a.title }}</text>
        <CitedSource :a="a.attribution" />
        <text class="small">请在限时内{{ lv.soft ? '在自己的工具里做完，交文件或链接，不用录屏' : '现场完成并录像' }}。</text>
        <view v-if="!lv.soft" class="code-box">
          <text class="small">本次挑战码（手写在纸上，开头和结尾对着镜头出示）</text>
          <text class="live-code">{{ lv.code }}</text>
        </view>
        <text class="h2">本次任务</text>
        <text class="stem pre" user-select selectable>{{ lv.statement }}</text>
        <view v-if="lv.soft" class="btn ghost sm" @click="copyTask">复制任务和材料</view>
        <text class="small ai-ok">{{ aiPolicy }}</text>
      </view>
      <GatewayCard :attempt-id="a.id" :status="a.status" />

      <view class="card">
        <text class="h2">{{ lv.soft ? '怎么交' : '录像要求' }}</text>
        <text v-for="(x, i) in lv.rules || []" :key="i" class="li">{{ i + 1 }}. {{ x }}</text>
      </view>

      <view v-if="lv.soft" class="card">
        <text class="h2">成品文件或链接</text>
        <view v-for="f in liveVids" :key="f.id" class="file">
          <image v-if="f.media === 'image' && f.url" class="thumb" :src="f.url" mode="aspectFill" />
          <text class="small fname">{{ f.name }} · {{ fmtSize(f.size_bytes) }}</text>
          <text class="del" @click="removeFile(f)">删除</text>
        </view>
        <text v-if="upPct >= 0" class="small">正在上传 {{ upPct }}%…</text>
        <view :class="['btn', 'ghost', 'sm', { off: busy || left <= 0 }]" @click="upload('final')">上传图片、PDF 或视频</view>
        <text class="small">或贴链接，每行一条（先设成任何人可以查看）</text>
        <textarea v-model="ws.linksText" class="ta short" maxlength="1600" placeholder="https://…" />
        <text v-if="linkErr" class="small err-t">{{ linkErr }}</text>
      </view>
      <view v-else class="card">
        <text class="h2">现场视频（1 段）</text>
        <view v-for="f in liveVids" :key="f.id" class="file vid">
          <video v-if="f.url" class="gimg" :src="f.url" controls :show-fullscreen-btn="false" />
          <text class="small fname">{{ liveVideoLine(f, lv) }}</text>
          <text class="del" @click="removeFile(f)">删除重传</text>
        </view>
        <text v-if="upPct >= 0" class="small">正在上传 {{ upPct }}%…（大文件请保持页面打开）</text>
        <view v-if="!liveVids.length" :class="['btn', 'ghost', 'sm', { off: busy || left <= 0 }]" @click="upload('final', 1, 'video')">上传视频（MP4／MOV，≤{{ lv.max_mb }}MB）</view>
      </view>

      <view class="card">
        <text class="h2">{{ lv.soft ? '结果和说明' : '读数与测试结果' }}</text>
        <textarea v-model="ws.note" class="ta short" maxlength="3000" :placeholder="lv.note_hint || '填写读数或测试结果'" />
        <text class="small">需与{{ lv.soft ? '交的文件' : '视频里的读数' }}一致；自动保存。</text>
        <text class="small">{{ lv.soft ? '工程文件，例如 ZIP、PSD' : '读数特写照片' }}（选填，作为过程文件）</text>
        <view v-for="f in procFiles" :key="f.id" class="file">
          <image v-if="f.media === 'image' && f.url" class="thumb" :src="f.url" mode="aspectFill" />
          <text class="small fname">{{ f.name }} · {{ fmtSize(f.size_bytes) }}</text>
          <text class="del" @click="removeFile(f)">删除</text>
        </view>
        <view :class="['btn', 'ghost', 'sm', { off: busy || left <= 0 }]" @click="upload('process')">上传{{ lv.soft ? '工程文件' : '照片' }}</view>
      </view>

      <view v-if="(a.rubric || []).length" class="card">
        <text class="h2">评审表（公开）</text>
        <text v-for="(x, i) in a.rubric" :key="i" class="li">{{ i + 1 }}. {{ x }}</text>
      </view>

      <view class="card">
        <text class="h2">交卷前检查</text>
        <view v-for="c in lvCheck.checks" :key="c.name" class="kv"><text>{{ c.name }}</text><text>{{ c.ok ? '✓' : '✗' }}</text></view>
      </view>
      <text v-if="error" class="small err-t pad">{{ error }}</text>
      <view class="actions">
        <view :class="['btn', 'primary', { off: busy || left <= 0 }]" @click="submitWork">交卷（交卷后不能修改）</view>
      </view>
    </template>

    <!-- 作答中 -->
    <template v-else-if="a.status === 'active' && a.current">
      <view class="bar">
        <text class="prog">第 {{ a.current.item_no }} / {{ a.n_items }} 项</text>
        <text :class="['clock', { warn: left <= 60 }]">{{ clock }}</text>
      </view>
      <view class="card">
        <text class="h1">{{ a.title }}</text>
        <CitedSource :a="a.attribution" />
        <text class="stem">{{ a.stem }}</text>
        <text class="small">{{ a.media_type === 'video' ? '暂停在出问题的画面，点“圈点”后在画面上点一下' : '在图上点出有问题的位置' }}，再选问题类型；每项最多 {{ a.max_marks_per_item }} 处，没有问题就直接提交。答完一项不能返回修改。</text>
        <text class="small ai-ok">{{ aiPolicy }}</text>
      </view>

      <view class="stage-wrap">
        <view class="stage" id="stage" @click="onTap">
          <image v-if="a.current.media_type === 'image'" class="media" :src="curMedia" mode="widthFix"
                 @error="mediaErr = true" />
          <video v-else id="clip" class="media" :src="curMedia" :controls="!markMode" :show-fullscreen-btn="false"
                 :enable-progress-gesture="!markMode" @timeupdate="onTime" @error="mediaErr = true" />
          <view v-if="a.current.media_type === 'video' && markMode" class="tap-layer" />
          <view v-for="(m, i) in marks" :key="i" :class="['dot', { sel: i === sel }]"
                :style="{ left: m.x * 100 + '%', top: m.y * 100 + '%' }" @click.stop="sel = i">{{ i + 1 }}</view>
        </view>
        <text v-if="mediaErr" class="small err-t">题图加载失败，请检查网络后重新进入本页（计时不会暂停）</text>
        <view v-if="a.current.media_type === 'video'" class="row-btns">
          <view :class="['btn', markMode ? 'primary' : 'ghost']" @click="toggleMark">{{ markMode ? '圈点中：点画面（再点此退出）' : '圈点' }}</view>
        </view>
      </view>

      <view v-if="marks.length" class="card">
        <text class="h2">已圈 {{ marks.length }} 处</text>
        <view v-for="(m, i) in marks" :key="i" :class="['mark', { sel: i === sel }]" @click="sel = i">
          <view class="row">
            <text class="li">第 {{ i + 1 }} 处<text v-if="typeof m.t === 'number'">（{{ m.t }} 秒）</text>：{{ m.category || '请选择问题类型' }}</text>
            <text class="del" @click.stop="del(i)">删除</text>
          </view>
          <view v-if="i === sel" class="chips">
            <view v-for="c in a.categories" :key="c" :class="['chip', { on: m.category === c }]" @click.stop="pick(i, c)">{{ c }}</view>
          </view>
        </view>
      </view>

      <text v-if="error" class="small err-t pad">{{ error }}</text>
      <view class="actions">
        <view :class="['btn', 'primary', { off: busy || left <= 0 }]" @click="submit">{{ submitLabel }}</view>
        <view :class="['link', { off: busy }]" @click="finishEarly">提前交卷</view>
      </view>
      <GatewayCard :attempt-id="a.id" :status="a.status" />
    </template>

    <!-- 作答中：寫提示詞題（M4-1b） -->
    <template v-else-if="a.status === 'active' && a.qtype === 'prompt_gen'">
      <view class="bar">
        <text class="prog">写提示词并生成</text>
        <text :class="['clock', { warn: left <= 60 }]">{{ clock }}</text>
      </view>
      <view class="card">
        <text class="h1">{{ a.title }}</text>
        <CitedSource :a="a.attribution" />
        <text class="stem">{{ a.stem }}</text>
        <text class="small ai-ok">{{ aiPolicy }}</text>
        <template v-if="a.brief">
          <view class="kv"><text>品牌与调性</text><text class="val">{{ a.brief.brand }}</text></view>
          <view class="kv"><text>目标人群</text><text class="val">{{ a.brief.audience }}</text></view>
          <text class="li">必须有：{{ (a.brief.must_have || []).join('；') }}</text>
          <text v-if="(a.brief.must_not || []).length" class="li">不能有：{{ a.brief.must_not.join('；') }}</text>
        </template>
        <text class="small">写提示词在题内生成图片，选出最好的 1 张，再填写最终提示词交卷。提示词与本题无关会被拒绝（不计额度）。</text>
        <text class="small">评分方式：按最终提示词是否写清每项「必须有」「不能有」及尺寸、用途、风格逐条评分，选定的图片只做参考检查。</text>
      </view>
      <GatewayCard :attempt-id="a.id" :status="a.status" />

      <view class="card">
        <view class="row"><text class="h2">题内生成</text><text class="small">{{ usageText }}</text></view>
        <text v-if="genOutage" class="small err-t">{{ genOutage }}</text>
        <textarea v-model="draft" class="ta" maxlength="1000" placeholder="写给 AI 的提示词：主体、场景、风格、构图、色彩、限制…" />
        <view :class="['btn', 'primary', { off: !genOk.ok || busy || left <= 0 }]" @click="generate">{{ genOk.ok ? '生成图片' : genOk.why }}</view>
        <view v-for="g in genList" :key="g.id" :class="['gen', { on: g.id === chosen }]" @click="choose(g)">
          <image v-if="g.url" class="gimg" :src="g.url" mode="widthFix" :show-menu-by-longpress="false" @longpress.prevent />
          <text class="small">{{ g.prompt }}</text>
          <text v-if="g.note" class="small err-t">{{ g.note }}</text>
          <text v-if="g.selectable" class="pick">{{ g.id === chosen ? '✓ 已选定' : '点此选定这张' }}</text>
        </view>
      </view>

      <view class="card">
        <text class="h2">最终提示词</text>
        <textarea v-model="finalPrompt" class="ta" maxlength="1000" placeholder="选定图片后会自动填入它的提示词，可再修改" />
      </view>
      <text v-if="error" class="small err-t pad">{{ error }}</text>
      <view class="actions">
        <view :class="['btn', 'primary', { off: busy || left <= 0 }]" @click="submitPrompt">交卷</view>
        <view :class="['link', { off: busy }]" @click="finishEarly">放弃并交卷</view>
      </view>
    </template>

    <!-- 作答中：固件題（M11-5c） -->
    <template v-else-if="a.status === 'active' && a.qtype === 'firmware' && fw">
      <view class="bar">
        <text class="prog">固件编程（模拟器判分）</text>
        <text :class="['clock', { warn: left <= 60 }]">{{ clock }}</text>
      </view>
      <view class="card">
        <text class="h1">{{ a.title }}</text>
        <CitedSource :a="a.attribution" />
        <text class="stem pre">{{ fw.statement || a.stem }}</text>
        <text class="small ai-ok">{{ aiPolicy }}</text>
        <text class="small">用 Arduino 写法（setup／loop、digitalRead、analogRead、millis、Serial 等）。试运行只跑 1 组公开样例；交卷后用 {{ fw.n_cases }} 组隐藏输入判分，全部通过才算通过，只能交一次。</text>
      </view>
      <GatewayCard :attempt-id="a.id" :status="a.status" />

      <view class="card">
        <view class="row"><text class="h2">代码</text><text class="small">{{ fwDraftLabel }}</text></view>
        <textarea v-model="fwCode" class="ta code" maxlength="-1" :disabled="left <= 0" auto-height
          placeholder="在这里写 Arduino 代码" @input="onFwInput" />
        <view class="row"><text class="small">{{ fwBytes }} / {{ fw.code_max }} 字节</text>
          <text :class="['link', { off: busy }]" @click="resetFw">恢复起始代码</text></view>
        <view :class="['btn', 'ghost', 'sm', { off: !fwRunBtn.ok }]" @click="runFw">{{ fwRunBtn.label }}</view>
      </view>

      <view v-if="fwSample" class="card">
        <text :class="['h2', fwSample.state === 'ok' ? 'ok-t' : 'err-t']">{{ fwSample.title }}</text>
        <text v-if="fwSample.detail" :class="['small', fwSample.state === 'compile_error' ? 'pre mono' : '']">{{ fwSample.detail }}</text>
        <view v-if="fwSample.lines.length" class="serial">
          <text class="small">串口输出（前 40 行，虚拟时间）</text>
          <text v-for="(l, i) in fwSample.lines" :key="i" class="mono line">{{ l.t }}  {{ l.text }}</text>
        </view>
      </view>
      <text v-if="error" class="small err-t pad">{{ error }}</text>
      <view class="actions">
        <view :class="['btn', 'primary', { off: busy || left <= 0 }]" @click="submitFw">交卷判分（只能交一次）</view>
        <view :class="['link', { off: busy }]" @click="finishEarly">放弃并交卷</view>
      </view>
    </template>

    <!-- 作答中：選擇題正式微驗證（M15-4）：整卷一次提交，程序判分；M16 改為場景背景、一屏一題 -->
    <template v-else-if="a.status === 'active' && a.qtype === 'choice' && a.choice_run">
      <view class="scene" :style="sceneStyle(sceneOf(a.skill_code))">
        <text class="sh1">{{ a.title }}</text>
        <CitedSource :a="a.attribution" />
        <template v-if="!a.choice_run.begun">
          <view class="rules">
            <text class="rt">开始前请确认</text>
            <text class="rl">· 共 {{ a.choice_run.total }} 题，答对 {{ a.choice_run.pass_need }} 题通过</text>
            <text class="rl">· 每题限时 {{ a.choice_run.limit_min }}–{{ a.choice_run.limit_max }} 秒，到时间自动提交</text>
            <text class="rl">· 答完不能返回；中途离开，当前题照常计时</text>
            <text class="rl b">· 不可使用 AI，也不可请他人代答</text>
            </view>
          <view class="agree" @click="chAgree = !chAgree"><text :class="['abox', { on: chAgree }]">{{ chAgree ? '✓' : '' }}</text><text class="rl">我会独立作答，不使用 AI</text></view>
          <view :class="['btn', 'primary', { off: busy || !chAgree }]" @click="choiceCall('begin', { agree: true })">开始答题</view>
        </template>
        <ExamChoice v-else :run="a.choice_run" :fails="chFails" @answer="(n, picked) => choiceCall('answer', { n, picked })" />
        <text v-if="error" class="ss serr">{{ error }}</text>
        <text v-if="a.choice_run.begun" class="ss">{{ aiPolicy }}</text>
      </view>
    </template>

    <!-- 作答中：操作模擬題（M16）：萬用表排故／海報排版／口播粗剪／布光 -->
    <template v-else-if="a.status === 'active' && a.qtype === 'sim_task' && a.sim">
      <view class="scene" :style="sceneStyle(a.sim.scene)">
        <view class="hud"><text class="prog">{{ a.sim.title }}</text><text :class="['hclock', { warn: left <= 60 }]">⏱ {{ clock }}</text></view>
        <view class="timebar"><view class="tf" :style="{ width: timePct + '%' }"></view></view>
        <text class="ss">{{ a.sim.stem }}</text>
        <SimPlayer v-if="simAns" :sim="a.sim.sim" :data="a.sim.data" :ans="simAns" :acts="simActs" :measure="simMeasure" :locked="left <= 0" />
        <text v-if="error" class="ss serr">{{ error }}</text>
        <view :class="['sbtn', { off: busy || left <= 0 }]" @click="submitSim">交卷（只能交一次）</view>
        <text :class="['ss', 'give', { off: busy }]" @click="finishEarly">放弃并交卷</text>
        <text class="ss">{{ aiPolicy }}</text>
      </view>
    </template>

    <!-- 作答中：MCP 協作題（M19）：人問需求 → 用戶自己的 AI 做 → 人驗收 -->
    <template v-else-if="a.status === 'active' && a.qtype === 'mcp_task' && a.mcp">
      <view class="scene">
        <view class="hud"><text class="prog">{{ a.mcp.title }}</text><text :class="['hclock', { warn: left <= 300 }]">⏱ {{ clock }}</text></view>
        <McpTask :key="a.id" :aid="a.id" :m="a.mcp" :base="`test/attempts/${a.id}/mcp`" :locked="busy || left <= 0" @run="mcpRun" @refresh="refresh" />
        <text v-if="error" class="ss serr">{{ error }}</text>
        <text :class="['ss', 'give', { off: busy }]" @click="finishEarly">放弃并交卷</text>
      </view>
    </template>

    <!-- 作答中：H3 規格題（M11-6d：3D 建模 STEP／PCB .kicad_pcb，上傳文件機器判分） -->
    <template v-else-if="a.status === 'active' && a.qtype === 'hwfile' && hw">
      <view class="bar">
        <text class="prog">{{ hw.family === 'pcb' ? 'PCB 设计' : '3D 建模' }}（机器判分）</text>
        <text :class="['clock', { warn: left <= 300 }]">{{ clock }}</text>
      </view>
      <view class="card tip"><text class="small">这道题需要用电脑上的建模／EDA 软件完成，再上传文件。</text></view>
      <view class="card">
        <text class="h1">{{ a.title }}</text>
        <CitedSource :a="a.attribution" />
        <text class="stem pre">{{ hw.statement || a.stem }}</text>
        <text class="small ai-ok">{{ aiPolicy }}</text>
        <text class="small">交卷后由机器逐项检查，全部通过才算通过，只能交一次。</text>
      </view>
      <GatewayCard :attempt-id="a.id" :status="a.status" />

      <view v-if="hw.starter" class="card">
        <text class="h2">初始工程</text>
        <text class="small">已放好元件封装和本次规格的设计规则（交卷时以平台规则为准）。用 KiCad 8 或 9 打开，完成后上传 board.kicad_pcb。</text>
        <view :class="['btn', 'ghost', 'sm', { off: busy }]" @click="downloadStarter">下载初始工程（zip）</view>
      </view>

      <view class="card">
        <text class="h2">上传{{ hw.file_label }}</text>
        <text class="small">{{ hwFileLine || `还没有上传。接受 ${hw.accept}，不超过 ${hwMax}。` }}</text>
        <text v-if="upPct >= 0" class="small">上传中 {{ upPct }}%</text>
        <view :class="['btn', 'ghost', 'sm', { off: busy || left <= 0 }]" @click="uploadHw">{{ hw.file ? '重新上传' : '选择文件上传' }}</view>
      </view>
      <text v-if="error" class="small err-t pad">{{ error }}</text>
      <view class="actions">
        <view :class="['btn', 'primary', { off: busy || left <= 0 }]" @click="submitHw">交卷判分（只能交一次）</view>
      </view>
    </template>

    <!-- 已結束 -->
    <template v-else>
      <ScoreHero :key="hero.title + hero.score" :tone="hero.tone" :score="hero.score" :title="(oc && oc.title) || hero.title" :sub="hero.sub" />
      <view v-if="a.status === 'grading'" class="card"><text class="small">{{ gradingText(a.qtype) }}</text></view>
      <OutcomeCard v-else :key="'o' + a.id" :a="a" :r="r" :report="rp" :region="region" />
      <view v-if="ap.show" class="card">
        <text class="h2">申诉</text>
        <text class="small">{{ ap.text }}</text>
        <text v-if="ap.reply" class="small">平台回复：{{ ap.reply }}</text>
        <template v-if="ap.can">
          <textarea v-model="appealReason" class="ta" maxlength="1000" placeholder="请说明你认为评审结论不合理的理由（10–1000 字）" auto-height />
          <view :class="['btn', 'ghost', { off: busy }]" @click="sendAppeal">提交申诉</view>
        </template>
      </view>
      <view v-if="a.status !== 'grading'" class="fold" @click="showDetail = !showDetail">{{ showDetail ? '收起' : needsAiLog(a.qtype) ? '看详细讲评和 AI 协作记录' : '看详细讲评' }}</view>
      <template v-if="showDetail">
      <view class="card result">
        <text class="h1">{{ a.title }}</text>
        <CitedSource :a="a.attribution" />
        <template v-if="r && r.prompt">
          <view v-for="c in r.checks" :key="c.name" class="kv"><text>{{ c.name }}</text><text>{{ c.ok ? '✓' : '✗' }}</text></view>
          <text class="small">{{ r.reason }}</text>
        </template>
        <template v-else-if="r && r.firmware">
          <view class="kv"><text>结果</text><text>{{ r.summary }}</text></view>
          <text class="small">{{ r.need }}</text>
          <text v-if="r.compileError" class="small pre mono err-t">{{ r.compileError }}</text>
          <view v-if="r.cases.length" class="sub">
            <text class="h2">隐藏测试组</text>
            <view v-for="c in r.cases" :key="c.no" class="case">
              <view class="kv"><text>第 {{ c.no }} 组</text><text :class="c.ok ? 'ok-t' : 'err-t'">{{ c.text }}</text></view>
              <text v-if="c.msg" class="small">{{ c.msg }}</text>
            </view>
          </view>
        </template>
        <template v-else-if="r && r.sim">
          <view class="kv"><text>结果</text><text>{{ r.summary }}</text></view>
          <text class="small">{{ r.need }}</text>
          <SimChecks :checks="r.checks" />
          <QcReveal v-if="r.reveal" :images="r.reveal" />
          <ShotReveal v-if="r.shots" :shots="r.shots" />
          <MatteReveal v-if="r.matte" :m="r.matte" />
          <ListingReveal v-if="r.listing" :m="r.listing" />
          <ToneReveal v-if="r.tone" :m="r.tone" />
          <CaptionReveal v-if="r.caption" :m="r.caption" />
          <StoryReveal v-if="r.story" :m="r.story" />
          <RecapReveal v-if="r.recap" :m="r.recap" />
          <RetouchReveal v-if="r.retouch" :m="r.retouch" />
          <DraftReveal v-if="r.draft" :m="r.draft" />
          <DubReveal v-if="r.dub" :m="r.dub" />
          <MotorReveal v-if="r.motor" :m="r.motor" />
          <AifwReveal v-if="r.aifw" :m="r.aifw" />
          <EdgeReveal v-if="r.edge" :m="r.edge" />
          <GaugeReveal v-if="r.gauge" :m="r.gauge" />
          <ApiReveal v-if="r.api" :m="r.api" />
          <AgentReveal v-if="r.agent" :m="r.agent" />
          <SwapReveal v-if="r.swap" :m="r.swap" />
          <RackReveal v-if="r.rack" :m="r.rack" />
          <SqlReveal v-if="r.sql" :m="r.sql" />
          <DashReveal v-if="r.dash" :m="r.dash" />
          <AiuiReveal v-if="r.aiui" :m="r.aiui" />
          <UiReveal v-if="r.ui" :m="r.ui" />
        </template>
        <template v-else-if="r && r.choice">
          <view class="kv"><text>结果</text><text>{{ r.summary }}</text></view>
          <text class="small">{{ r.need }}</text>
          <view v-for="(it, i) in a.choice || []" :key="i" class="sub">
            <text class="qt">{{ i + 1 }}. {{ it.q }}</text>
            <ChoiceImages v-if="it.images" :images="it.images" />
            <template v-if="r.items[i]">
              <view v-for="(o, j) in it.options" :key="j" :class="['copt', { ok: r.raw[i].answer.includes(j), on: r.raw[i].mine.includes(j) }]">
                <text>{{ 'ABCDEF'[j] }}. {{ o }}</text>
              </view>
              <text :class="['small', r.items[i].correct ? 'ok-t' : 'err-t']">{{ r.items[i].mark }} · {{ r.items[i].mine }} · {{ r.items[i].answer }}</text>
              <text v-if="r.items[i].explain" class="small">解析：{{ r.items[i].explain }}</text>
            </template>
          </view>
        </template>
        <template v-else-if="r && r.hwfile">
          <view class="kv"><text>结果</text><text>{{ r.summary }}</text></view>
          <text v-if="r.need" class="small">{{ r.need }}</text>
          <text v-if="r.error" class="small err-t">{{ r.error }}</text>
          <view v-if="r.checks.length" class="sub">
            <text class="h2">逐项检查</text>
            <view v-for="c in r.checks" :key="c.key" class="case">
              <view class="kv"><text>{{ c.name }}</text><text :class="c.ok ? 'ok-t' : 'err-t'">{{ c.text }}</text></view>
              <text v-if="c.msg" class="small">{{ c.msg }}</text>
            </view>
          </view>
        </template>
        <template v-else-if="r && !r.expired">
          <view class="kv"><text>查准率（圈的点里有多少是真问题）</text><text>{{ r.precision }}</text></view>
          <view class="kv"><text>查全率（真问题找到了多少）</text><text>{{ r.recall }}</text></view>
          <view class="kv"><text>问题类型选对</text><text>{{ r.categoryAccuracy }}</text></view>
          <view class="kv"><text>漏掉 / 误报</text><text>{{ r.missed }} / {{ r.falseMarks }}</text></view>
          <text class="small">{{ r.need }}</text>
          <view v-if="r.byCat.length" class="sub">
            <text class="h2">按问题类型</text>
            <view v-for="c in r.byCat" :key="c.name" class="kv"><text>{{ c.name }}</text><text>找到 {{ c.found }} / {{ c.total }}</text></view>
          </view>
        </template>
        <text v-else-if="r" class="small">{{ r.reason }}。{{ r.void ? '' : '本次不计分，记为未通过。' }}</text>
      </view>
      <template v-if="r && r.ai">
        <view class="card">
          <text class="h2">{{ r.ai.heading }}</text>
          <text class="small">{{ r.ai.need }}</text>
          <view v-for="c in r.ai.criteria" :key="'c' + c.no" class="sub">
            <view class="kv"><text>{{ c.no }}. {{ c.name }}</text><text :class="c.ok ? 'ok-t' : 'err-t'">{{ c.level }}</text></view>
            <text class="small">{{ c.reason }}</text>
          </view>
        </view>
        <view v-if="r.ai.imageCheck" class="card">
          <text class="h2">图片检查（仅供参考）</text>
          <view v-for="(x, i) in r.ai.imageCheck.items" :key="'ic' + i" class="sub">
            <view class="kv"><text>{{ x.name }}</text><text :class="x.cls">{{ x.text }}</text></view>
            <text v-if="x.note" class="small">{{ x.note }}</text>
          </view>
          <text v-if="!r.ai.imageCheck.items.length" class="small">本次没能检查图片。</text>
        </view>
        <view v-if="r.ai.deliverables.length" class="card">
          <text class="h2">成品逐项判断</text>
          <view v-for="d in r.ai.deliverables" :key="'d' + d.no" class="sub">
            <view class="kv"><text>成品 {{ d.no }} · {{ d.name }}</text><text :class="d.ok ? 'ok-t' : 'err-t'">{{ d.text }}</text></view>
            <text v-if="d.reason" class="small">{{ d.reason }}</text>
          </view>
        </view>
        <view v-if="r.ai.summary || r.ai.suggestions.length" class="card">
          <text class="h2">总评与改进建议</text>
          <text v-if="r.ai.summary" class="stem">{{ r.ai.summary }}</text>
          <text v-for="(t, i) in r.ai.suggestions" :key="'s' + i" class="li">· {{ t }}</text>
        </view>
      </template>
      <template v-if="rp">
        <view :class="['card', { up: rp.stage.up }]">
          <text class="h2">{{ rp.stage.text }}</text>
          <view class="ladder">
            <text v-for="(s, i) in rp.ladder" :key="s.name" :class="['step', { on: s.on }]">{{ s.name }}{{ i < rp.ladder.length - 1 ? ' →' : '' }}</text>
          </view>
          <text class="small">{{ rp.next }}</text>
          <text v-if="peerPending" class="small">{{ peerPending }}</text>
        </view>
        <view v-if="rp.missed.length" class="card">
          <text class="h2">漏掉的问题（{{ rp.missed.length }}）</text>
          <view v-for="(m, i) in rp.missed" :key="'m' + i" class="sub">
            <text class="li">{{ m.head }}</text>
            <text v-if="m.reason" class="small">原因：{{ m.reason }}</text>
          </view>
        </view>
        <view v-if="rp.falseMarks.length" class="card">
          <text class="h2">误报（圈了但不是问题，{{ rp.falseMarks.length }}）</text>
          <text v-for="(f, i) in rp.falseMarks" :key="'f' + i" class="li">{{ f }}</text>
        </view>
      </template>
      <AiLogCard v-if="a.status === 'submitted' && needsAiLog(a.qtype)" :attempt-id="a.id" />
      <view v-if="a.qtype === 'firmware' && fw && fw.code && a.status !== 'active'" class="card">
        <text class="h2">提交的代码</text>
        <text class="small pre mono">{{ fw.code }}</text>
      </view>
      <view v-if="a.qtype === 'hwfile' && hw && a.status !== 'active'" class="card">
        <text class="h2">本次规格</text>
        <text class="small pre">{{ hw.statement }}</text>
        <text v-if="hw.file" class="small">提交的文件：{{ hw.file.name }} · {{ hwFmtBytes(hw.file.size) }}</text>
      </view>
      <view v-if="a.qtype === 'live_task' && lv && a.status !== 'active'" class="card">
        <text class="h2">本次任务<text v-if="lv.code">（挑战码 {{ lv.code }}）</text></text>
        <text class="small pre">{{ lv.statement }}</text>
        <text v-if="work && work.draft && work.draft.note" class="small">{{ lv.soft ? '填写的结果' : '填写的读数' }}：{{ work.draft.note }}</text>
      </view>
      <view v-if="(a.qtype === 'work_brief' || a.qtype === 'live_task') && work && work.items.length" class="card">
        <text class="h2">交卷文件（{{ work.items.length }}）</text>
        <view v-for="f in work.items" :key="f.id" class="file">
          <image v-if="f.media === 'image' && f.url" class="thumb" :src="f.url" mode="aspectFill" />
          <text class="small fname">{{ f.role === 'final' ? '成品' : '过程' }} · {{ f.name }} · {{ fmtSize(f.size_bytes) }}</text>
        </view>
      </view>
      <JourneyCard v-if="a.status !== 'grading'" :key="'j' + a.id + (r && r.pending ? 'p' : '')" :attempt-id="a.id" :region="region" />
      </template>
      <view class="actions"><view class="link" @click="back">返回关卡</view></view>
    </template>
  </view>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { onLoad, onUnload } from '@dcloudio/uni-app'
import { call, requireLogin, session, store } from '../../utils/session.js'
import {
  fmtClock, remainingAt, toRel, addMark, setCategory, removeMark, checkMarks, payload, submitText, resultView,
  testPageUrl, reportView, resultPageUrl, genUsageText, canGenerate, genOutageNote, hasPending, genItemView, checkPromptSubmit,
  needGradePoll, heroView, mediaSrc, preloadTarget, staleItems,
} from '../../utils/test.js'
import {
  acceptExt, fmtLeft, fmtSize, precheck, usageLine, fromDraft, draftBody, checkLinks, assign, unassign, dropId,
  delivView, localCheck, isDirty, saveText, savedGenIds, genKinds, useAi, overwrites,
} from '../../utils/work.js'
import { appealError, appealView, peerPendingText } from '../../utils/review.js'
import AiLogCard from '../../components/AiLogCard.vue'
import GatewayCard from '../../components/GatewayCard.vue'
import CitedSource from '../../components/CitedSource.vue'
import ChoiceImages from '../../components/ChoiceImages.vue'
import ExamChoice from '../../components/ExamChoice.vue'
import SimPlayer from '../../components/SimPlayer.vue'
import { absData, apiUrl } from '../../utils/net.js'
import McpTask from '../../components/McpTask.vue'
import WorkAi from '../../components/WorkAi.vue'
import SimChecks from '../../components/SimChecks.vue'
import ShotReveal from '../../components/ShotReveal.vue'
import ListingReveal from '../../components/ListingReveal.vue'
import ToneReveal from '../../components/ToneReveal.vue'
import CaptionReveal from '../../components/CaptionReveal.vue'
import StoryReveal from '../../components/StoryReveal.vue'
import RecapReveal from '../../components/RecapReveal.vue'
import RetouchReveal from '../../components/RetouchReveal.vue'
import DraftReveal from '../../components/DraftReveal.vue'
import DubReveal from '../../components/DubReveal.vue'
import MotorReveal from '../../components/MotorReveal.vue'
import AifwReveal from '../../components/AifwReveal.vue'
import EdgeReveal from '../../components/EdgeReveal.vue'
import ApiReveal from '../../components/ApiReveal.vue'
import AgentReveal from '../../components/AgentReveal.vue'
import SwapReveal from '../../components/SwapReveal.vue'
import RackReveal from '../../components/RackReveal.vue'
import SqlReveal from '../../components/SqlReveal.vue'
import DashReveal from '../../components/DashReveal.vue'
import AiuiReveal from '../../components/AiuiReveal.vue'
import UiReveal from '../../components/UiReveal.vue'
import GaugeReveal from '../../components/GaugeReveal.vue'
import MatteReveal from '../../components/MatteReveal.vue'
import QcReveal from '../../components/QcReveal.vue'
import ScoreHero from '../../components/ScoreHero.vue'
import OutcomeCard from '../../components/OutcomeCard.vue'
import JourneyCard from '../../components/JourneyCard.vue'
import { emptyAnswer, missing, sceneOf, sceneStyle } from '../../utils/sim.js'
import { outcome } from '../../utils/goal.js'
import { loadSfx, playFx } from '../../utils/sfx.js'
import { AL_POLICY_FALLBACK, needsAiLog } from '../../utils/ailog.js'
import { utf8Bytes, checkCode, initialCode, sampleView, runButton, draftText, DRAFT_SAVE_MS } from '../../utils/firmware.js'
import { precheckFile, fileLine, submitConfirm, gradingText, fmtBytes as hwFmtBytes, DEFAULT_MAX_BYTES } from '../../utils/hwfile.js'
import { precheckVideo, liveVideos, videoLine as liveVideoLine, liveCheck, liveSubmitConfirm, precheckDeliverable, VIDEO_EXT, FILE_EXT } from '../../utils/livetask.js'

const skill = ref('')
const region = ref('mainland')
const a = ref(null)
const marks = ref([])
const sel = ref(-1)
const error = ref('')
const busy = ref(false)
const mediaErr = ref(false)
const markMode = ref(false)
const left = ref(0)
const aiPolicy = computed(() => (a.value && a.value.ai_policy) || AL_POLICY_FALLBACK) // M11-3：作答允許 AI
let fetchedAt = 0
let curTime = 0
let timer = null
let expiryCheck = null
let gradePoll = null // M4-4b 待 AI 評分輪詢（評分 cron 每 5 分鐘，頁面每 20 秒刷新一次）
const GRADE_POLL_MS = 20000
// M4-1b 寫提示詞題
const gen = ref(null)
const draft = ref('')
const finalPrompt = ref('')
const chosen = ref(0)
let genPoll = null
let workInited = false
const usageText = computed(() => genUsageText(gen.value && gen.value.usage, genKind.value))
const genKind = ref('image') // M4-3c 作品題可切換圖片／視頻；寫提示詞題固定圖片
const genOk = computed(() => canGenerate(gen.value, genKind.value))
const genList = computed(() => ((gen.value && gen.value.items) || []).map(genItemView).reverse())

// M4-3b 作品驗證題：編輯狀態 ws（說明、生成記錄、鏈接、成品對應），改動後 2 秒自動保存
const ws = ref(fromDraft(null))
const saveState = ref('saved')
const savedAt = ref('')
const upPct = ref(-1)
let savedBody = null
let saveTimer = null
const work = computed(() => (a.value && a.value.work) || null)
const noteMin = computed(() => ((work.value && work.value.limits) || {}).note_min || 20)
const dv = computed(() => delivView(work.value, ws.value.deliv))
const procFiles = computed(() => ((work.value && work.value.items) || []).filter((i) => i.role === 'process'))
const unusedFinals = computed(() => {
  const used = new Set(Object.values(ws.value.deliv || {}).flat())
  return ((work.value && work.value.items) || []).filter((i) => i.role === 'final' && !used.has(i.id))
})
const usage = computed(() => usageLine(work.value))
const genOutage = computed(() => genOutageNote(gen.value)) // M15-10
const genDone = computed(() => ((gen.value && gen.value.items) || []).filter((i) => i.status === 'done').length)
const check = computed(() => localCheck(work.value, ws.value, genDone.value))
const wGenKinds = computed(() => genKinds(gen.value))
const savedGens = computed(() => savedGenIds(work.value))
const linkErr = computed(() => checkLinks(ws.value.linksText, ((work.value && work.value.limits) || {}).links_max || 5))
const saveLabel = computed(() => saveText(saveState.value, savedAt.value))
const longClock = computed(() => fmtLeft(left.value))
// M11-7（b）實物現場題：本次任務（接口 live）、已上傳視頻、本地交卷檢查；說明欄 ws.note 作讀數，沿用作品題草稿自動保存
const lv = computed(() => (a.value && a.value.live) || null)
const isLive = computed(() => !!a.value && a.value.qtype === 'live_task')
const liveVids = computed(() => liveVideos(work.value))
const lvCheck = computed(() => liveCheck(work.value, ws.value.note, lv.value, ws.value.linksText))

// M17-12 選擇題：先確認規則，再逐題提交；失敗時重新讀取（服務端會處理已超時的題）
const chAgree = ref(false)
const chFails = ref(0)
async function choiceCall(act, body) {
  if (busy.value || (act === 'begin' && !chAgree.value)) return
  busy.value = true
  error.value = ''
  try { apply(await call('POST', `test/attempts/${a.value.id}/choice-${act}?script=hans`, body)) }
  catch (e) { await refresh(); chFails.value++; if (a.value.status === 'active') error.value = e.message }
  finally { busy.value = false }
}

// M16 操作模擬題：作答存本機（刷新不丟），測量由服務端記錄，交卷只能一次
const simAns = ref(null)
const simActs = ref([])
let simFor = 0
const simKey = () => `pp_sim_${a.value.id}`
/** M16-6：找錯、提示詞、固件、規格、作品、現場題作答中也用考場場景和頂部時間條（選擇題和模擬題自帶 .scene）。 */
const inExam = computed(() => !!a.value && a.value.status === 'active' && !['choice', 'sim_task'].includes(a.value.qtype))
const timePct = computed(() => (a.value ? Math.max(0, Math.min(100, (left.value / a.value.time_limit_sec) * 100)) : 0))
const hero = computed(() => heroView(r.value, a.value && a.value.status))
watch(simAns, (v) => { if (v && a.value && a.value.status === 'active' && simFor === a.value.id) store.set(simKey(), JSON.stringify(v)) }, { deep: true })

function initSim() {
  simFor = a.value.id
  simActs.value = a.value.sim.acts
  let v = null
  try { v = JSON.parse(store.get(simKey()) || 'null') } catch (e) { v = null }
  simAns.value = v || emptyAnswer(a.value.sim.sim, a.value.sim.data)
}

async function simMeasure(q) {
  const x = (await call('POST', `test/attempts/${a.value.id}/sim-act?script=hans`, q)).act
  simActs.value = [...simActs.value, x]
  return x
}

/** M19 協作題：提問、粘貼成果、驗收交卷。 */
async function mcpRun(step, body) {
  if (busy.value || left.value <= 0) return
  error.value = ''
  busy.value = true
  try { apply(await call('POST', `test/attempts/${a.value.id}/mcp/${step}?script=hans`, body)) }
  catch (e) { error.value = e.message }
  finally { busy.value = false }
}

function submitSim() {
  if (busy.value || left.value <= 0) return
  uni.showModal({
    title: '确认交卷', content: missing(a.value.sim.sim, simAns.value, a.value.sim.data) + '交卷后不能修改，确定交卷？',
    success: async (x) => {
      if (!x.confirm) return
      error.value = ''
      busy.value = true
      try { apply(await call('POST', `test/attempts/${a.value.id}/sim-submit?script=hans`, { answer: simAns.value })) }
      catch (e) { error.value = e.message; await refresh() }
      finally { busy.value = false }
    },
  })
}

// M11-5（c）固件題：代碼編輯、草稿自動保存、試運行、交卷
const fw = computed(() => (a.value && a.value.firmware) || null)
const fwCode = ref('')
const fwState = ref('saved')
const fwSampleRaw = ref(null)
const fwSamplesLeft = ref(0)
let fwSaved = ''
let fwTimer = null
let fwInited = false
let fwRunning = false
const fwBytes = computed(() => utf8Bytes(fwCode.value))
const fwDraftLabel = computed(() => draftText(fwState.value))
const fwSample = computed(() => sampleView(fwSampleRaw.value))
const fwRunBtn = computed(() => runButton(fwSamplesLeft.value, busy.value, left.value))

/** 固件題初次載入：編輯器填入草稿或起始代碼，記下剩餘試運行次數。 */
function initFw() {
  fwCode.value = initialCode(fw.value)
  fwSaved = fw.value.code || ''
  fwSamplesLeft.value = fw.value.samples_left
  fwState.value = 'saved'
}

function onFwInput() {
  fwState.value = fwCode.value === fwSaved ? 'saved' : 'dirty'
  if (fwTimer) clearTimeout(fwTimer)
  fwTimer = setTimeout(saveFwDraft, DRAFT_SAVE_MS)
}

/** 保存固件題草稿（超上限或無改動時不發請求）。 */
async function saveFwDraft() {
  if (fwTimer) { clearTimeout(fwTimer); fwTimer = null }
  if (!a.value || a.value.status !== 'active' || a.value.qtype !== 'firmware') return
  const code = fwCode.value
  if (code === fwSaved || utf8Bytes(code) > ((fw.value && fw.value.code_max) || 20000)) return
  fwState.value = 'saving'
  try {
    await call('PUT', `test/attempts/${a.value.id}/fw-draft?script=hans`, { code })
    fwSaved = code
    fwState.value = fwCode.value === code ? 'saved' : 'dirty'
  } catch (e) { fwState.value = 'error' }
}

function resetFw() {
  if (busy.value || !fw.value) return
  uni.showModal({
    title: '恢复起始代码',
    content: '当前代码会被替换为起始代码，确定？',
    success: (res) => { if (res.confirm) { fwCode.value = fw.value.starter || ''; onFwInput() } },
  })
}

/** 試運行公開樣例（同時保存草稿）。 */
async function runFw() {
  if (!fwRunBtn.value.ok || fwRunning) return
  const chk = checkCode(fwCode.value, fw.value.code_max)
  if (!chk.ok) { error.value = chk.msg; return }
  error.value = ''
  busy.value = true; fwRunning = true
  const code = fwCode.value
  try {
    const res = await call('POST', `test/attempts/${a.value.id}/fw-run?script=hans`, { code })
    fwSampleRaw.value = res.sample
    fwSamplesLeft.value = res.samples_left
    fwSaved = code
    if (fwCode.value === code) fwState.value = 'saved'
  } catch (e) { error.value = e.message } finally { busy.value = false; fwRunning = false }
}

/** 交卷判分（只能一次）。 */
function submitFw() {
  if (busy.value || left.value <= 0) return
  const chk = checkCode(fwCode.value, fw.value.code_max)
  if (!chk.ok) { error.value = chk.msg; return }
  uni.showModal({
    title: '交卷判分',
    content: `用当前代码跑 ${fw.value.n_cases} 组隐藏测试，交卷后不能修改。确定交卷？`,
    success: async (res) => {
      if (!res.confirm) return
      error.value = ''
      busy.value = true
      if (fwTimer) { clearTimeout(fwTimer); fwTimer = null }
      try {
        apply(await call('POST', `test/attempts/${a.value.id}/fw-submit?script=hans`, { code: fwCode.value }))
      } catch (e) { error.value = e.message; await refresh() } finally { busy.value = false }
    },
  })
}

// M11-6（d）H3 規格題：上傳文件、下載初始工程、交卷
const hw = computed(() => (a.value && a.value.hwfile) || null)
const hwFileLine = computed(() => fileLine(hw.value))
const hwMax = computed(() => hwFmtBytes((hw.value && hw.value.max_bytes) || DEFAULT_MAX_BYTES))

/** 選文件 → 預檢 → 上傳（覆蓋本題已上傳的文件）。 */
function uploadHw() {
  if (busy.value || left.value <= 0) return
  uni.chooseFile({
    count: 1, type: 'all', extension: hw.value.accept.split(','),
    success: (res) => {
      const f = res.tempFiles && res.tempFiles[0]
      const chk = precheckFile(f, hw.value)
      if (!chk.ok) { error.value = chk.msg; return }
      error.value = ''
      busy.value = true
      upPct.value = 0
      const s = session()
      const task = uni.uploadFile({
        // H5 的 uploadFile 需同時傳 file 和 filePath
        url: apiUrl(`/api/test/attempts/${a.value.id}/hw-file?script=hans`), file: f, filePath: f.path, name: 'file',
        header: s ? { Authorization: `Bearer ${s.token}` } : {},
        success: (r) => {
          let d = null
          try { d = absData(typeof r.data === 'string' ? JSON.parse(r.data) : r.data) } catch (e) { d = null }
          if (r.statusCode >= 200 && r.statusCode < 300 && d && d.attempt) {
            apply(d)
            uni.showToast({ title: '已上传', icon: 'none' })
          } else {
            const det = d && d.detail
            error.value = typeof det === 'string' ? det : r.statusCode === 413 ? '文件太大' : `上传失败（${r.statusCode}）`
          }
        },
        fail: () => { error.value = '上传失败，请检查网络' },
        complete: () => { busy.value = false; upPct.value = -1 },
      })
      if (task && task.onProgressUpdate) task.onProgressUpdate((p) => { upPct.value = p.progress })
    },
  })
}

/** 下載 PCB 初始工程 zip（帶登錄令牌取文件，再交給瀏覽器保存）。 */
async function downloadStarter() {
  if (busy.value) return
  if (typeof fetch !== 'function' || typeof document === 'undefined') { error.value = '请在电脑浏览器中下载初始工程'; return }
  busy.value = true
  error.value = ''
  try {
    const s = session()
    const r = await fetch(apiUrl(`/api/test/attempts/${a.value.id}/hw-starter`), { headers: s ? { Authorization: `Bearer ${s.token}` } : {} })
    if (!r.ok) {
      let msg = `下载失败（${r.status}）`
      try { const d = await r.json(); if (typeof d.detail === 'string') msg = d.detail } catch (e) { /* 非 JSON */ }
      throw new Error(msg)
    }
    const url = URL.createObjectURL(await r.blob())
    const el = document.createElement('a')
    el.href = url
    el.download = `pcb-a${a.value.id}.zip`
    document.body.appendChild(el)
    el.click()
    el.remove()
    setTimeout(() => URL.revokeObjectURL(url), 10000)
  } catch (e) { error.value = e.message } finally { busy.value = false }
}

/** 交卷判分（只能一次）；沒上傳文件時提醒會記未通過。 */
function submitHw() {
  if (busy.value || left.value <= 0) return
  uni.showModal({
    title: '交卷判分', content: submitConfirm(hw.value),
    success: async (res) => {
      if (!res.confirm) return
      error.value = ''
      busy.value = true
      try { apply(await call('POST', `test/attempts/${a.value.id}/hw-submit?script=hans`)) } catch (e) { error.value = e.message; await refresh() }
      finally { busy.value = false }
    },
  })
}

/** 作品題初次載入：用服務端草稿初始化編輯狀態。 */
function initWork() {
  ws.value = fromDraft(a.value.work && a.value.work.draft)
  savedBody = draftBody(ws.value)
  savedAt.value = (a.value.work && a.value.work.draft && a.value.work.draft.saved_at) || ''
  saveState.value = 'saved'
}

watch(ws, () => {
  if (!a.value || a.value.status !== 'active' || !['work_brief', 'live_task'].includes(a.value.qtype)) return
  if (!isDirty(ws.value, savedBody)) return
  saveState.value = 'dirty'
  scheduleSave(2000)
}, { deep: true })

function scheduleSave(ms) {
  if (saveTimer) clearTimeout(saveTimer)
  saveTimer = setTimeout(saveDraft, ms)
}

/** 自動保存草稿；鏈接格式不對時先不保存（其他內容等改正後一起存）；失敗 10 秒後重試。 */
async function saveDraft() {
  saveTimer = null
  if (!a.value || a.value.status !== 'active' || linkErr.value) return
  const body = draftBody(ws.value)
  if (JSON.stringify(body) === JSON.stringify(savedBody)) { saveState.value = 'saved'; return }
  saveState.value = 'saving'
  try {
    const res = await call('PUT', `test/attempts/${a.value.id}/draft?script=hans`, body)
    savedBody = body
    savedAt.value = res.draft.saved_at
    saveState.value = isDirty(ws.value, savedBody) ? 'dirty' : 'saved'
    if (saveState.value === 'dirty') scheduleSave(2000)
  } catch (e) {
    saveState.value = 'error'
    if (/已交卷|已作废|已结束|超时/.test(e.message)) { await refresh(); return }
    scheduleSave(10000)
  }
}

/** M19-11：輪詢到的文件列表和 AI 交的內容；用戶正在改的草稿在 ws 裡，不受影響。 */
function onWork(w) { if (a.value && a.value.status === 'active' && !busy.value) a.value = { ...a.value, work: w } }
/** 採用 AI 交的一版；會蓋掉自己寫的說明時先問。 */
function takeAi(ai) {
  const go = () => { ws.value = useAi(ws.value, work.value); uni.showToast({ title: '已放入，请逐项验收', icon: 'none' }) }
  if (!overwrites(ws.value, ai)) { go(); return }
  uni.showModal({ title: '用 AI 的这一版', content: '你写的说明和记录会换成 AI 写的，确定？', success: (x) => { if (x.confirm) go() } })
}

const look = (f) => uni.previewImage({ urls: [f.url] })
function pickFile(no, id) { ws.value = { ...ws.value, deliv: assign(ws.value.deliv, no, id) } }
function unpick(no, id) { ws.value = { ...ws.value, deliv: unassign(ws.value.deliv, no, id) } }

/** 上機題：把任務和材料複製出去，貼到自己的工具裡用。 */
function copyTask() {
  uni.setClipboardData({ data: lv.value.statement, showToast: false, success: () => uni.showToast({ title: '已复制', icon: 'none' }),
    fail: () => uni.showToast({ title: '复制失败，请长按文字选取', icon: 'none' }) })
}

/** 選文件 → 預檢 → 上傳；成品上傳成功後自動放入第 no 項。 */
function upload(role, no, media) {
  if (busy.value || left.value <= 0) return
  const softFinal = isLive.value && role === 'final' && lv.value.soft // 2026-12-28：上機題交圖片、PDF、視頻
  const liveFinal = isLive.value && role === 'final' && !softFinal // M11-7b：現場題成品只收 1 段視頻，上限按 live.max_mb
  const ext = softFinal ? FILE_EXT : liveFinal ? VIDEO_EXT : role === 'final' && media ? acceptExt('final').filter((e) => (media === 'video') === ['.mp4', '.mov'].includes(e)) : acceptExt(role)
  uni.chooseFile({
    count: 1, type: 'all', extension: ext,
    success: (res) => {
      const f = res.tempFiles && res.tempFiles[0]
      if (!f) return
      const chk = softFinal ? precheckDeliverable(f, lv.value, work.value) : liveFinal ? precheckVideo(f, lv.value, work.value) : precheck(f, role, work.value)
      if (!chk.ok) { error.value = chk.msg; return }
      error.value = ''
      busy.value = true
      upPct.value = 0
      const s = session()
      const task = uni.uploadFile({
        // H5 的 uploadFile 沒有 filePath 會直接回調失敗（請求仍發出），所以 file 和 filePath 都要傳
        url: apiUrl(`/api/test/attempts/${a.value.id}/uploads?script=hans`), file: f, filePath: f.path, name: 'file', formData: { role },
        header: s ? { Authorization: `Bearer ${s.token}` } : {},
        success: (r) => {
          let d = null
          try { d = absData(typeof r.data === 'string' ? JSON.parse(r.data) : r.data) } catch (e) { d = null }
          if (r.statusCode >= 200 && r.statusCode < 300 && d && d.work) {
            a.value = { ...a.value, work: d.work }
            if (role === 'final' && no) pickFile(no, d.upload.id)
            uni.showToast({ title: '已上传', icon: 'none' })
          } else {
            const det = d && d.detail
            error.value = typeof det === 'string' ? det : r.statusCode === 413 ? '文件太大' : `上传失败（${r.statusCode}）`
          }
        },
        fail: () => { error.value = '上传失败，请检查网络' },
        complete: () => { busy.value = false; upPct.value = -1 },
      })
      if (task && task.onProgressUpdate) task.onProgressUpdate((p) => { upPct.value = p.progress })
    },
  })
}

function removeFile(f) {
  if (busy.value) return
  uni.showModal({
    title: '删除文件', content: `删除「${f.name}」？`,
    success: async (res) => {
      if (!res.confirm) return
      busy.value = true
      try {
        const d = await call('DELETE', `test/attempts/${a.value.id}/uploads/${f.id}?script=hans`)
        a.value = { ...a.value, work: d.work }
        // 服務端已從草稿移除該文件的對應；本地同步，並把已保存內容視為同步移除
        ws.value = { ...ws.value, deliv: dropId(ws.value.deliv, f.id) }
        if (savedBody) savedBody = { ...savedBody, deliverables: dropId(savedBody.deliverables, f.id) }
      } catch (e) { error.value = e.message } finally { busy.value = false }
    },
  })
}

/** 作品題交卷（帶上最新草稿）；機器檢查不過時提醒會記未通過。 */
function submitWork() {
  if (busy.value || left.value <= 0) return
  if (linkErr.value) { error.value = linkErr.value; return }
  const bad = check.value.checks.filter((c) => !c.ok).map((c) => c.name)
  uni.showModal({
    title: '交卷',
    content: isLive.value ? liveSubmitConfirm(lvCheck.value)
      : bad.length ? `还没完成：${bad.join('、')}。现在交卷会记为未通过，确定？` : '交卷后不能再修改和上传，确定交卷？',
    success: async (res) => {
      if (!res.confirm) return
      if (saveTimer) { clearTimeout(saveTimer); saveTimer = null }
      busy.value = true
      try {
        apply(await call('POST', `test/attempts/${a.value.id}/submit-work?script=hans`, draftBody(ws.value)))
      } catch (e) { error.value = e.message; await refresh() } finally { busy.value = false }
    },
  })
}

const clock = computed(() => fmtClock(left.value))
const r = computed(() => resultView(a.value && a.value.result))
const showDetail = ref(false) // M18-3 逐項明細默認收起
const oc = computed(() => outcome(r.value, null, rp.value, a.value && a.value.choice))
const rp = computed(() => reportView(a.value && a.value.report))
// M6-6：同行評審申訴（F-REV-5）與「待同行」標示（F-REV-7）
const ap = computed(() => appealView(a.value && a.value.appeal_state, a.value && a.value.result))
const peerPending = computed(() => peerPendingText(a.value && a.value.report && a.value.report.stage && a.value.report.stage.peer_pending))
const appealReason = ref('')

/** 提交申訴（每份一次，二次確認）；成功後刷新結果。 */
function sendAppeal() {
  if (busy.value) return
  const msg = appealError(appealReason.value)
  if (msg) return uni.showToast({ title: msg, icon: 'none' })
  uni.showModal({
    title: '提交申诉', content: '每份作品只能申诉一次，确定提交？',
    success: async (m) => {
      if (!m.confirm) return
      busy.value = true
      try {
        await call('POST', `test/attempts/${a.value.id}/appeal?script=hans`, { reason: appealReason.value.trim() })
        uni.showToast({ title: '已提交申诉', icon: 'none' })
        apply(await call('GET', `test/attempts/${a.value.id}?script=hans`))
      } catch (e) {
        uni.showToast({ title: e.message, icon: 'none' })
      }
      busy.value = false
    },
  })
}
const submitLabel = computed(() => (left.value <= 0 ? '时间到' : submitText(marks.value, a.value.current.item_no >= a.value.n_items)))

// M10-5 題圖預載：作答當前項時把下一項取成內存 blob（不落盤緩存，接口仍 no-store），換項時直接顯示
const preCache = ref({})
const preInflight = new Set()
const curMedia = computed(() => mediaSrc(preCache.value, a.value && a.value.current))

/** 釋放已用完的預載，並在需要時後台預取下一項（失敗靜默，換項時退回簽名鏈接）。 */
function preloadNext() {
  const stale = staleItems(preCache.value, a.value)
  if (stale.length) {
    const c = { ...preCache.value }
    stale.forEach((no) => { URL.revokeObjectURL(c[no]); delete c[no] })
    preCache.value = c
  }
  const t = preloadTarget(a.value, preCache.value, preInflight)
  if (!t || typeof fetch !== 'function') return
  preInflight.add(t.no)
  fetch(t.url).then((r) => (r.ok ? r.blob() : null)).then((b) => {
    if (b && a.value && a.value.status === 'active' && a.value.current.item_no < t.no) {
      preCache.value = { ...preCache.value, [t.no]: URL.createObjectURL(b) }
    }
  }).catch(() => {}).finally(() => preInflight.delete(t.no))
}

/** 接收接口返回的記錄：換項時清空圈點，並重設倒計時。 */
function apply(res) {
  const was = a.value && a.value.status
  const prevNo = a.value && a.value.current && a.value.current.item_no
  a.value = res.attempt
  fetchedAt = Date.now()
  left.value = a.value.remaining_sec
  if (!a.value.current || a.value.current.item_no !== prevNo) {
    marks.value = []; sel.value = -1; mediaErr.value = false; markMode.value = false; curTime = 0
  }
  preloadNext()
  if (a.value.status !== 'active') {
    stopTimer()
    if (was === 'active' && a.value.result) { // M16 剛交卷：結算音效、回到頂部
      store.remove(`pp_sim_${a.value.id}`)
      if (a.value.result.passed !== null && !a.value.result.void) playFx(a.value.result.passed ? 'win' : 'lose', loadSfx(store))
      uni.pageScrollTo({ scrollTop: 0, duration: 0 })
    }
    if (needGradePoll(a.value)) gradePoll = setTimeout(refresh, GRADE_POLL_MS) // M4-4b 待 AI 評分時定時刷新
    else if (a.value.status === 'grading') gradePoll = setTimeout(refresh, a.value.qtype === 'hwfile' ? 5000 : 3000) // M11-5c 固件題／M11-6d 規格題判分中
  }
  else if (a.value.qtype === 'sim_task') { if (simFor !== a.value.id) initSim() } // M16
  else if (a.value.qtype === 'firmware' && !fwInited) { fwInited = true; initFw() }
  else if (a.value.qtype === 'prompt_gen' && !gen.value) loadGen()
  else if (a.value.qtype === 'work_brief' && !workInited) { workInited = true; initWork(); loadGen() }
  else if (a.value.qtype === 'live_task' && !workInited) { workInited = true; initWork() } // M11-7b 現場題
}

/** 讀本題生成記錄；有排隊／生成中的每 3 秒再取一次。 */
async function loadGen() {
  if (genPoll) { clearTimeout(genPoll); genPoll = null }
  try {
    gen.value = (await call('GET', `test/attempts/${a.value.id}/generations?script=hans`)).generations
  } catch (e) { error.value = e.message; return }
  if (hasPending(gen.value.items) && a.value.status === 'active') genPoll = setTimeout(loadGen, 3000)
}

async function generate() {
  if (busy.value || left.value <= 0 || !genOk.value.ok) return
  const p = draft.value.trim()
  if (!p) { error.value = '请先写提示词'; return }
  error.value = ''
  busy.value = true
  try {
    const res = await call('POST', `test/attempts/${a.value.id}/generations?script=hans`, { kind: genKind.value, prompt: p })
    gen.value = res.generations
    if (res.request.status === 'rejected') uni.showToast({ title: '提示词与本题无关，未生成', icon: 'none' })
    if (hasPending(gen.value.items)) genPoll = setTimeout(loadGen, 3000)
  } catch (e) {
    error.value = e.message
    loadGen() // M15-10：失败原因可能是 AI 服务暂停，刷新面板显示说明
  } finally { busy.value = false }
}

/** M4-3c：把一條已完成的題內生成存為成品；清單裡有同類型且還空著的項，自動放入第一項。 */
async function saveGen(g) {
  if (busy.value || left.value <= 0) return
  error.value = ''
  busy.value = true
  try {
    const d = await call('POST', `test/attempts/${a.value.id}/uploads/from-gen?script=hans`, { gen_id: g.id })
    a.value = { ...a.value, work: d.work }
    const empty = dv.value.find((x) => x.media === d.upload.media && !x.files.length)
    if (empty) pickFile(empty.no, d.upload.id)
    uni.showToast({ title: empty ? `已放入成品 ${empty.no}` : '已存为成品', icon: 'none' })
  } catch (e) { error.value = e.message } finally { busy.value = false }
}

function choose(g) {
  if (!g.selectable) return
  chosen.value = g.id
  if (!finalPrompt.value.trim()) finalPrompt.value = g.prompt
}

async function submitPrompt() {
  if (busy.value || left.value <= 0) return
  const chk = checkPromptSubmit(finalPrompt.value, chosen.value)
  if (!chk.ok) { error.value = chk.msg; return }
  error.value = ''
  busy.value = true
  try {
    apply(await call('POST', `test/attempts/${a.value.id}/submit-prompt?script=hans`, { prompt: finalPrompt.value.trim(), gen_id: chosen.value }))
  } catch (e) { error.value = e.message; await refresh() } finally { busy.value = false }
}

function tick() {
  if (!a.value || a.value.status !== 'active') return
  left.value = remainingAt(a.value.remaining_sec, fetchedAt, Date.now())
  if (left.value <= 0 && !expiryCheck) {
    // 截止後服務端還有 10 秒寬限；過後再取一次記錄，顯示作廢結果
    expiryCheck = setTimeout(refresh, 12000)
  }
}

function stopTimer() {
  if (timer) { clearInterval(timer); timer = null }
  if (expiryCheck) { clearTimeout(expiryCheck); expiryCheck = null }
  if (genPoll) { clearTimeout(genPoll); genPoll = null }
  if (saveTimer) { clearTimeout(saveTimer); saveTimer = null }
  if (gradePoll) { clearTimeout(gradePoll); gradePoll = null }
  if (fwTimer) { clearTimeout(fwTimer); fwTimer = null }
}

async function refresh() {
  expiryCheck = null
  try { apply(await call('GET', `test/attempts/${a.value.id}?script=hans`)) } catch (e) { error.value = e.message }
}

/** 開題（或續做）；帶 attempt 參數時只讀取該次記錄。 */
async function start(attemptId, recheck) {
  error.value = ''
  try {
    apply(attemptId ? await call('GET', `test/attempts/${encodeURIComponent(attemptId)}?script=hans`)
      : await call('POST', 'test/start?script=hans', { skill_code: skill.value, ...(recheck ? { recheck: true } : {}) }))
    if (a.value.status === 'active') timer = setInterval(tick, 1000)
  } catch (e) {
    error.value = e.message
  }
}

function onTime(e) {
  curTime = (e && e.detail && e.detail.currentTime) || 0
}

function toggleMark() {
  markMode.value = !markMode.value
  if (markMode.value) uni.createVideoContext('clip').pause()
}

/** 點擊畫面 → 新增圈點（視頻只在圈點模式下，並記當前播放時間）。 */
function onTap(e) {
  if (!a.value || !a.value.current || left.value <= 0) return
  const isVideo = a.value.current.media_type === 'video'
  if (isVideo && !markMode.value) return
  const pt = e && e.detail ? { x: e.detail.x, y: e.detail.y } : null
  uni.createSelectorQuery().select('#stage').boundingClientRect((rect) => {
    const res = addMark(marks.value, toRel(pt, rect), a.value.max_marks_per_item, isVideo ? curTime : null)
    if (res.error) return uni.showToast({ title: res.error, icon: 'none' })
    if (res.marks !== marks.value) { marks.value = res.marks; sel.value = res.marks.length - 1 }
  }).exec()
}

function pick(i, c) {
  marks.value = setCategory(marks.value, i, c)
  sel.value = -1
  error.value = ''
}

function del(i) {
  marks.value = removeMark(marks.value, i)
  sel.value = -1
}

/** 提交當前項；最後一項提交即交卷。 */
async function submit() {
  if (busy.value || left.value <= 0) return
  const chk = checkMarks(marks.value)
  if (!chk.ok) { error.value = chk.msg; sel.value = marks.value.findIndex((m) => !m.category); return }
  error.value = ''
  busy.value = true
  try {
    apply(await call('POST', `test/attempts/${a.value.id}/items/${a.value.current.item_no}?script=hans`,
      { marks: payload(marks.value, a.value.current.media_type) }))
  } catch (e) {
    error.value = e.message
    await refresh()
  } finally {
    busy.value = false
  }
}

function finishEarly() {
  if (busy.value) return
  uni.showModal({
    title: '提前交卷',
    content: genOutage.value && a.value.qtype === 'prompt_gen' ? 'AI 服务暂停，本次作答将作废，不计次数。确定放弃？'
      : a.value.qtype === 'prompt_gen' ? '没有提交最终提示词和选定图片，本题记为未通过。确定交卷？'
      : ['sim_task', 'mcp_task'].includes(a.value.qtype) ? '放弃后本题记为未通过。确定放弃？'
      : a.value.qtype === 'firmware' ? '按最后自动保存的代码判分（没有保存过代码则记为未通过），交卷后不能修改。确定交卷？'
      : '当前项和后面没答的项都按“没有圈点”计分，交卷后不能修改。确定交卷？',
    success: async (res) => {
      if (!res.confirm) return
      busy.value = true
      if (a.value.qtype === 'firmware') await saveFwDraft() // 先把頁面上的代碼存為草稿再按草稿判分
      try { apply(await call('POST', `test/attempts/${a.value.id}/finish?script=hans`)) } catch (e) { error.value = e.message; await refresh() }
      finally { busy.value = false }
    },
  })
}

function back() {
  const pages = getCurrentPages()
  if (pages.length > 1) return uni.navigateBack()
  uni.redirectTo({ url: `/pages/skills/detail?code=${encodeURIComponent(skill.value)}&region=${region.value}` })
}

onLoad((q) => {
  skill.value = (q && q.skill) || ''
  region.value = q && q.region === 'hk' ? 'hk' : 'mainland'
  if (!skill.value) { error.value = '缺少技能参数'; return }
  const attemptId = q && q.attempt
  const self = attemptId ? resultPageUrl(attemptId, skill.value, region.value) : testPageUrl(skill.value, region.value)
  if (!requireLogin(self)) return
  start(attemptId, !!(q && q.recheck))
})
onUnload(() => {
  Object.values(preCache.value).forEach((u) => URL.revokeObjectURL(u)) // M10-5 釋放預載
  const pending = !!saveTimer // 離開頁面時有未保存的草稿就立即保存一次
  const fwPending = !!fwTimer
  stopTimer()
  if (pending) saveDraft()
  if (fwPending) saveFwDraft()
})
</script>

<style scoped>
.rules { display: flex; flex-direction: column; gap: 10px; padding: 18px 16px; border-radius: 18px; background: rgba(18,26,48,.82); border: 1px solid rgba(255,255,255,.16); }
.rt { font-size: 18px; font-weight: 700; color: #fff; } .rl { font-size: 15px; line-height: 1.6; color: #e8edf8; } .rl.b { font-weight: 700; color: #ffd166; }
.agree { display: flex; align-items: center; gap: 10px; min-height: 48px; } .abox { width: 24px; height: 24px; border-radius: 6px; border: 2px solid var(--gold); color: var(--ink); text-align: center; line-height: 24px; font-weight: 700; flex-shrink: 0; } .abox.on { background: #ffd166; }
.page { min-height: 100vh; background: var(--bg); color: var(--text); padding-bottom: 40px; }
/* M16 沉浸式考場 */
/* M16-6：其餘題型的考場：場景背景、深色頂欄＋時間條，題面卡片保持淺色便於長文閱讀和編碼 */
.exam { background-color: #0a1020; background-size: 100% auto; background-repeat: no-repeat; background-position: top center; }
.exam .bar { background: rgba(10,16,32,.94); border-bottom: 0; padding-bottom: 14px; } .exam .bar .prog { color: #d5deee; } .exam .bar .clock { color: #fff; } .exam .bar .clock.warn { color: #ff9b8f; }
.exam .bar::after { content: ''; position: absolute; left: 0; bottom: 0; height: 5px; width: var(--t, 100%); border-radius: 0 3px 3px 0; background: linear-gradient(90deg, #ff8a65, #ffd166 40%, #4fd18b); transition: width 1s linear; }
.exam .card { border-radius: 16px; background: var(--panel); box-shadow: 0 6px 22px rgba(0,0,0,.28); }
.exam .actions .btn.primary { background: #ffd166; color: #1a1f26; font-weight: 700; min-height: 50px; border-radius: 14px; } .exam .actions .link { color: #c6d1e6; } .exam > .err-t { color: #ffb199; }
@media (min-width: 700px) { .exam > .card, .exam > .actions, .exam > .stage-wrap, .exam > .pad { max-width: 640px; margin-left: auto; margin-right: auto; box-sizing: border-box; } }
/* M16-8：桌面寬屏內容限寬居中，背景仍鋪滿 */
.scene > * { width: 100%; max-width: 560px; margin-left: auto; margin-right: auto; box-sizing: border-box; }
.scene { min-height: 100vh; padding: 12px 16px 40px; box-sizing: border-box; display: flex; flex-direction: column; gap: 12px; color: #fff; background-color: #0a1020; background-size: 100% auto; background-repeat: no-repeat; background-position: top center; }
.hud { display: flex; justify-content: space-between; align-items: center; } .scene .prog { color: #d5deee; } .hclock { font-size: 18px; font-weight: 800; font-variant-numeric: tabular-nums; } .hclock.warn { color: #ff9b8f; }
.timebar { height: 5px; border-radius: 3px; background: rgba(255,255,255,.16); overflow: hidden; flex-shrink: 0; } .tf { height: 100%; background: linear-gradient(90deg, #ff8a65, #ffd166 40%, #4fd18b); transition: width 1s linear; }
.sh1 { font-size: 20px; font-weight: 800; } .ss { font-size: 13px; line-height: 1.6; color: #c6d1e6; } .serr { color: #ffb199; } .give { text-align: center; text-decoration: underline; min-height: 36px; line-height: 36px; }
.sbtn { min-height: 50px; border-radius: 14px; background: #ffd166; color: #1a1f26; font-weight: 700; font-size: 16px; display: flex; align-items: center; justify-content: center; } .sbtn.off { opacity: .5; }
.qt { display: block; font-size: 15px; font-weight: 600; line-height: 1.6; }
.copt { margin-top: 8px; padding: 11px 12px; border: 1px solid var(--line); border-radius: 10px; font-size: 14px; line-height: 1.5; }
.copt.on { border-color: var(--gold); background: var(--tint); }
.copt.ok, .copt.ok.on { border-color: var(--ok); background: var(--ok-soft); font-size: 14px; color: var(--text); }
.bar { position: sticky; top: 0; z-index: 5; display: flex; justify-content: space-between; align-items: center;
  padding: 10px 16px; background: var(--panel); border-bottom: 1px solid var(--line); }
.prog { font-size: 14px; color: var(--mut); }
.clock { font-size: 18px; font-weight: 700; font-variant-numeric: tabular-nums; color: var(--link); }
.clock.warn { color: var(--bad); }
.code-box { margin: 10px 0; padding: 10px; border: 1px dashed var(--gold); border-radius: 8px; display: flex; flex-direction: column; align-items: center; }
.live-code { font-size: 40px; font-weight: 800; letter-spacing: 10px; color: var(--link); font-family: monospace; }
.card { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 6px; }
.card.err { color: var(--bad); }
.hint { margin: 24px 16px; color: var(--mut); font-size: 13px; }
.h1 { font-size: 17px; font-weight: 700; }
.h2 { font-size: 15px; font-weight: 700; }
.stem { font-size: 14px; line-height: 1.7; }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.err-t { color: var(--bad); }
.ok-t { color: var(--ok); }
.warn-t { color: var(--gold); }
.pad { display: block; padding: 8px 16px 0; }
.stage-wrap { margin: 10px 16px 0; }
.stage { position: relative; width: 100%; background: #111; border-radius: 8px; overflow: hidden; line-height: 0; }
.media { width: 100%; display: block; }
video.media, .stage video { height: 56vw; }
.tap-layer { position: absolute; inset: 0; background: rgba(29, 78, 160, 0.08); }
.dot { position: absolute; width: 26px; height: 26px; margin: -13px 0 0 -13px; border-radius: 50%;
  border: 2px solid #ffd400; background: rgba(0, 0, 0, 0.35); color: #fff; font-size: 12px; line-height: 22px; text-align: center; }
.dot.sel { border-color: var(--line); }
.row-btns { display: flex; margin-top: 8px; }
.row { display: flex; justify-content: space-between; align-items: center; }
.mark { padding: 8px 0; border-top: 1px solid var(--line); }
.mark.sel .li { font-weight: 600; }
.li { font-size: 14px; line-height: 1.6; }
.del { font-size: 13px; color: var(--bad); padding-left: 12px; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.chip { font-size: 13px; padding: 5px 10px; border-radius: 14px; border: 1px solid var(--line); color: var(--text); }
.chip.on { background: var(--gold); border-color: var(--gold); color: var(--ink); }
.actions { margin: 16px; display: flex; flex-direction: column; align-items: center; gap: 12px; }
.btn { width: 100%; text-align: center; padding: 12px 0; border-radius: 22px; font-size: 15px; box-sizing: border-box; }
.row-btns .btn { padding: 8px 0; font-size: 14px; }
.btn.primary { background: var(--gold); color: var(--ink); }
.btn.ghost { border: 1px solid var(--gold); color: var(--link); background: var(--panel); }
.btn.off, .link.off { opacity: 0.5; }
.link { font-size: 13px; color: var(--mut); text-decoration: underline; }
.result { align-items: stretch; }
@media (min-width: 700px) { .page:not(.exam) > *:not(.hero):not(.scene) { max-width: 620px; margin-left: auto; margin-right: auto; box-sizing: border-box; } }
.big { font-size: 26px; font-weight: 800; }
.big.pass { color: var(--ok); }
.big.fail { color: var(--bad); }
.big.wait { color: var(--link); }
.ta { width: 100%; min-height: 84px; box-sizing: border-box; padding: 8px; border: 1px solid var(--line); border-radius: 8px; font-size: 14px; background: var(--panel); }
.val { text-align: right; flex: 1; }
.gen { padding: 8px; border: 1px solid var(--line); border-radius: 8px; display: flex; flex-direction: column; gap: 4px; }
.gen.on { border-color: var(--gold); background: var(--tint); }
.file.vid { flex-wrap: wrap; }
.file.vid .gimg { flex: 0 0 100%; pointer-events: auto; }
.gimg { width: 100%; border-radius: 6px; -webkit-touch-callout: none; pointer-events: none; }
.pick { font-size: 13px; color: var(--link); font-weight: 600; }
.kv { display: flex; justify-content: space-between; gap: 12px; font-size: 14px; line-height: 1.7; }
.sub { margin-top: 6px; display: flex; flex-direction: column; gap: 2px; }
.card.up { border-color: var(--ok); background: var(--ok-soft); }
.ladder { display: flex; flex-wrap: wrap; gap: 4px; }
.step { font-size: 12px; color: var(--mut); }
.step.on { color: var(--link); font-weight: 700; }
.card.tip { background: var(--gold-soft); border-color: var(--line); }
.fold { margin: 16px 16px 0; min-height: 48px; display: flex; align-items: center; justify-content: center; font-size: 15px; color: var(--link); }
.ai-ok { color: var(--ok); }
.deliv { padding-top: 8px; border-top: 1px solid var(--line); gap: 4px; }
.ok { flex-shrink: 0; white-space: nowrap; font-size: 12px; color: var(--bad); }
.ok.on { color: var(--ok); font-size: 15px; }
.file { display: flex; align-items: center; gap: 8px; padding: 4px 0; }
.thumb { width: 48px; height: 48px; border-radius: 6px; background: var(--sunk); flex-shrink: 0; }
.fname { flex: 1; word-break: break-all; }
.btn.sm { padding: 8px 0; font-size: 14px; margin-top: 4px; }
.ta.short { min-height: 56px; }
.pre { white-space: pre-wrap; word-break: break-word; }
.mono, .ta.code { font-family: ui-monospace, Menlo, Consolas, monospace; }
.ta.code { min-height: 300px; font-size: 13px; line-height: 1.5; }
.serial { display: flex; flex-direction: column; gap: 1px; padding: 8px; background: #111; border-radius: 6px; }
.serial .small { color: var(--mut); }
.serial .line { font-size: 12px; color: #d8f5d0; white-space: pre-wrap; word-break: break-all; }
.case { padding: 4px 0; border-top: 1px solid var(--line); }
</style>
