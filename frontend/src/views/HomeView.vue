<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import { request } from '../api/client'
import { learningApi } from '../api/learning'
import { homeworkApi } from '../api/homework'
import { practiceApi } from '../api/practice'
import { useAuthStore } from '../stores/auth'

type Journey = 'teacher' | 'student'

const auth = useAuthStore()
const portal = ref<HTMLElement | null>(null)
const liveStatus = ref<'checking' | 'online' | 'offline'>('checking')
const activeJourney = ref<Journey>(auth.user?.role === 'student' ? 'student' : 'teacher')
const statsLoading = ref(false)
const stats = ref({ classes: 0, courses: 0, assignments: 0, practices: 0 })
let observer: IntersectionObserver | null = null
let pointerFrame = 0

const primaryTarget = computed(() => auth.user ? '/app/' : '/login/')
const primaryLabel = computed(() => auth.user ? '进入我的工作台' : '登录开启学习')
const statusLabel = computed(() => ({ checking: '正在连接', online: '服务在线', offline: '连接异常' })[liveStatus.value])
const hasLiveStats = computed(() => Boolean(auth.user) && !statsLoading.value)
const statCards = computed(() => [
  { icon: 'class', label: '可访问班级', value: stats.value.classes, unit: '个', tone: 'blue' },
  { icon: 'course', label: '课程空间', value: stats.value.courses, unit: '门', tone: 'violet' },
  { icon: 'homework', label: '作业任务', value: stats.value.assignments, unit: '项', tone: 'orange' },
  { icon: 'practice', label: '练习挑战', value: stats.value.practices, unit: '项', tone: 'green' },
])

const journeys = {
  teacher: {
    eyebrow: '教师端 · 教学控制台',
    title: '从组织课堂，到看见每个人的进度',
    description: '班级、学生、课程、知识点、作业与练习保持同一条数据链，减少在不同工具之间反复切换。',
    points: ['创建班级并批量导入学生', '发布作业，跟踪提交与批改', '配置练习题并查看自动判分结果'],
    action: '进入教学工作台',
    to: '/app/',
  },
  student: {
    eyebrow: '学生端 · 成长空间',
    title: '任务更清楚，反馈来得更及时',
    description: '课程内容、待办作业、练习结果与教师反馈集中呈现，让每一次完成都有回响。',
    points: ['查看所属班级与课程内容', '在线提交作业并接收批改反馈', '完成练习后即时获得判分与解析'],
    action: '进入学习工作台',
    to: '/app/',
  },
}
const currentJourney = computed(() => journeys[activeJourney.value])

function scrollToStory() {
  document.querySelector('#story')?.scrollIntoView({ behavior: 'smooth' })
}

function handlePointer(event: PointerEvent) {
  if (event.pointerType === 'touch') return
  cancelAnimationFrame(pointerFrame)
  pointerFrame = requestAnimationFrame(() => {
    const x = (event.clientX / window.innerWidth - 0.5).toFixed(3)
    const y = (event.clientY / window.innerHeight - 0.5).toFixed(3)
    portal.value?.style.setProperty('--pointer-x', x)
    portal.value?.style.setProperty('--pointer-y', y)
  })
}

function handleScroll() {
  portal.value?.style.setProperty('--page-scroll', String(Math.min(window.scrollY, 900)))
  revealVisible()
}

function revealVisible() {
  document.querySelectorAll<HTMLElement>('[data-reveal]:not(.is-visible)').forEach((element) => {
    const rect = element.getBoundingClientRect()
    if (rect.top < window.innerHeight * 0.94 && rect.bottom > 0) element.classList.add('is-visible')
  })
}

async function loadLiveData() {
  try {
    await request<{ status: string }>('/health/')
    liveStatus.value = 'online'
  } catch {
    liveStatus.value = 'offline'
  }

  if (!auth.user) return
  statsLoading.value = true
  try {
    const [classData, courseData, assignmentData, practiceData] = await Promise.all([
      learningApi.classes(), learningApi.courses(), homeworkApi.assignments(), practiceApi.practices(),
    ])
    stats.value = {
      classes: classData.count,
      courses: courseData.count,
      assignments: assignmentData.count,
      practices: practiceData.count,
    }
  } catch {
    // The portal remains useful when a role cannot access one of the aggregate endpoints.
  } finally {
    statsLoading.value = false
  }
}

onMounted(async () => {
  window.addEventListener('pointermove', handlePointer, { passive: true })
  window.addEventListener('scroll', handleScroll, { passive: true })
  handleScroll()
  await nextTick()
  observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => entry.isIntersecting && entry.target.classList.add('is-visible'))
  }, { threshold: 0.14 })
  document.querySelectorAll('[data-reveal]').forEach((element) => observer?.observe(element))
  revealVisible()
  await loadLiveData()
})

onBeforeUnmount(() => {
  window.removeEventListener('pointermove', handlePointer)
  window.removeEventListener('scroll', handleScroll)
  cancelAnimationFrame(pointerFrame)
  observer?.disconnect()
})
</script>

<template>
  <div ref="portal" class="portal">
    <div class="ambient ambient-a" aria-hidden="true" />
    <div class="ambient ambient-b" aria-hidden="true" />

    <header class="portal-nav">
      <RouterLink class="portal-brand" to="/" aria-label="伴学小叮当首页">
        <img class="brand-symbol" src="/brand-logo.png" alt="" />
        <span><strong>伴学小叮当</strong><small>LEARNING COMPANION</small></span>
      </RouterLink>
      <nav class="nav-links" aria-label="门户导航">
        <a href="#story">产品能力</a>
        <a href="#journey">使用场景</a>
        <a href="#architecture">平台架构</a>
      </nav>
      <RouterLink class="nav-action" :to="primaryTarget">
        <span>{{ auth.user ? '工作台' : '登录' }}</span><AppIcon name="arrow" :size="16" />
      </RouterLink>
    </header>

    <main>
      <section class="hero-section">
        <div class="hero-copy">
          <div class="live-pill hero-enter hero-enter-1">
            <i :class="liveStatus" /><span>{{ statusLabel }}</span><b />Vue × Django 动态平台
          </div>
          <h1 class="hero-enter hero-enter-2">
            让学习轨迹<br />
            <span>持续生长。</span>
          </h1>
          <p class="hero-intro hero-enter hero-enter-3">
            连接账号、班级、课程、作业与练习。每一次发布、提交、批改与判分，都由真实数据驱动并沉淀为清晰的学习过程。
          </p>
          <div class="hero-actions hero-enter hero-enter-4">
            <RouterLink class="portal-button primary" :to="primaryTarget">
              {{ primaryLabel }}<AppIcon name="arrow" :size="18" />
            </RouterLink>
            <button class="portal-button ghost" type="button" @click="scrollToStory">
              探索平台<span class="down-arrow">↓</span>
            </button>
          </div>
        </div>

        <div class="hero-stage hero-enter hero-enter-3" aria-label="动态教学工作台预览">
          <div class="orbit orbit-one" aria-hidden="true" />
          <div class="orbit orbit-two" aria-hidden="true" />
          <div class="stage-glow" aria-hidden="true" />
          <article class="workspace-window">
            <header class="window-bar">
              <div class="window-dots"><i /><i /><i /></div>
              <span>实时学习空间</span>
              <span class="window-live"><i /> LIVE</span>
            </header>
            <div class="window-layout">
              <aside class="mini-sidebar">
                <img class="mini-logo" src="/brand-logo.png" alt="" />
                <i class="active" /><i /><i /><i />
              </aside>
              <div class="window-content">
                <div class="window-heading"><span>今日概览</span><small>{{ auth.user?.display_name || '你的学习空间' }}</small></div>
                <div class="mini-stats">
                  <div v-for="item in statCards" :key="item.label" :class="`mini-stat ${item.tone}`">
                    <AppIcon :name="item.icon" :size="16" />
                    <span>{{ item.label }}</span>
                    <strong>{{ hasLiveStats ? item.value : '·' }}<small v-if="hasLiveStats">{{ item.unit }}</small></strong>
                  </div>
                </div>
                <div class="progress-panel">
                  <div class="progress-copy"><small>学习闭环</small><strong>内容与反馈持续流动</strong></div>
                  <div class="progress-ring"><span>∞</span></div>
                </div>
                <div class="activity-lines"><i /><i /><i /><i /></div>
              </div>
            </div>
          </article>
          <div class="float-chip chip-top"><span>实时</span> 数据连接</div>
          <div class="float-chip chip-bottom"><AppIcon name="practice" :size="16" /> 自动判分</div>
        </div>

        <div class="hero-foot hero-enter hero-enter-4">
          <span>SCROLL TO DISCOVER</span><i />
          <p>面向教师与学生的统一数字学习空间</p>
        </div>
      </section>

      <section class="marquee-section" aria-label="平台能力">
        <div class="marquee-track">
          <span v-for="round in 2" :key="round">
            账号管理 <i /> 班级协作 <i /> 课程内容 <i /> 作业批改 <i /> 练习闯关 <i /> 自动判分 <i /> 学情反馈 <i />
          </span>
        </div>
      </section>

      <section id="story" class="story-section content-width">
        <header class="section-lead" data-reveal>
          <p><span>01</span> 一个完整的学习闭环</p>
          <h2>不是信息孤岛，<br /><em>而是持续发生的过程。</em></h2>
          <div class="lead-side"><i /><p>所有核心业务均连接 Django API 与数据库。页面呈现随身份、权限和真实操作实时变化。</p></div>
        </header>

        <div class="bento-grid">
          <article class="bento-card bento-main" data-reveal>
            <div class="card-number">A / 01</div>
            <div class="network-visual" aria-hidden="true">
              <div class="network-core"><img src="/brand-logo.png" alt="" /></div>
              <span class="node node-a">班级</span><span class="node node-b">课程</span>
              <span class="node node-c">作业</span><span class="node node-d">练习</span>
              <i class="line line-a" /><i class="line line-b" /><i class="line line-c" /><i class="line line-d" />
            </div>
            <div class="card-copy"><span>统一连接</span><h3>一条数据链，贯穿教与学</h3><p>账号归属班级，班级连接课程，课程承载知识点、作业与练习，权限与数据边界始终清楚。</p></div>
          </article>
          <article class="bento-card bento-purple" data-reveal>
            <div class="card-number">B / 02</div>
            <div class="signal-visual" aria-hidden="true"><i /><i /><i /><i /><i /></div>
            <div class="card-copy"><span>即时反馈</span><h3>完成之后，马上知道下一步</h3><p>提交、批改、自动判分和解析形成连续反馈。</p></div>
          </article>
          <article class="bento-card bento-light" data-reveal>
            <div class="card-number">C / 03</div>
            <div class="role-orbit" aria-hidden="true"><span>教师</span><b>×</b><span>学生</span></div>
            <div class="card-copy"><span>角色协同</span><h3>同一平台，不同视角</h3><p>教师关注组织与进度，学生聚焦任务与成长。</p></div>
          </article>
        </div>
      </section>

      <section id="journey" class="journey-section">
        <div class="content-width journey-layout">
          <div class="journey-intro" data-reveal>
            <p class="section-index"><span>02</span> 双端体验</p>
            <h2>在同一条轨道上，<br />看见不同的风景。</h2>
            <div class="journey-switch" role="tablist" aria-label="选择使用场景">
              <button :class="{ active: activeJourney === 'teacher' }" role="tab" type="button" :aria-selected="activeJourney === 'teacher'" @click="activeJourney = 'teacher'">教师视角</button>
              <button :class="{ active: activeJourney === 'student' }" role="tab" type="button" :aria-selected="activeJourney === 'student'" @click="activeJourney = 'student'">学生视角</button>
            </div>
          </div>
          <div class="journey-panel" :class="activeJourney" data-reveal>
            <div class="journey-panel-copy" :key="activeJourney">
              <p>{{ currentJourney.eyebrow }}</p>
              <h3>{{ currentJourney.title }}</h3>
              <div class="journey-description">{{ currentJourney.description }}</div>
              <ul><li v-for="(point, index) in currentJourney.points" :key="point"><span>0{{ index + 1 }}</span>{{ point }}</li></ul>
              <RouterLink class="journey-link" :to="auth.user ? currentJourney.to : '/login/'">{{ currentJourney.action }}<AppIcon name="arrow" :size="17" /></RouterLink>
            </div>
            <div class="journey-art" aria-hidden="true">
              <span class="art-label">{{ activeJourney === 'teacher' ? 'TEACH' : 'LEARN' }}</span>
              <div class="art-disc"><strong>{{ activeJourney === 'teacher' ? '教' : '学' }}</strong><i /><i /><i /></div>
              <div class="art-card art-card-a">{{ activeJourney === 'teacher' ? '发布任务' : '接收任务' }}</div>
              <div class="art-card art-card-b">{{ activeJourney === 'teacher' ? '查看进度' : '获得反馈' }}</div>
            </div>
          </div>
        </div>
      </section>

      <section id="architecture" class="architecture-section content-width">
        <header class="architecture-head" data-reveal>
          <p class="section-index"><span>03</span> 动态架构</p>
          <h2>界面在动，<br />数据也在真实流动。</h2>
        </header>
        <div class="flow-map" data-reveal>
          <div class="flow-node"><small>交互界面</small><strong>Vue 3</strong><span>响应式体验</span></div>
          <div class="flow-path"><i /><span>API</span><i /></div>
          <div class="flow-node center"><small>业务中枢</small><strong>Django</strong><span>权限与规则</span></div>
          <div class="flow-path"><i /><span>DATA</span><i /></div>
          <div class="flow-node"><small>数据底座</small><strong>Database</strong><span>持续沉淀</span></div>
        </div>
        <p class="architecture-note" data-reveal>视觉动效遵循系统的真实状态，不用静态假数据制造“动态感”。</p>
      </section>

      <section class="final-section">
        <div class="final-orbit" aria-hidden="true"><i /><i /><i /></div>
        <div class="final-copy content-width" data-reveal>
          <p>从今天的一个任务开始</p>
          <h2>让每一步学习，<br /><span>都有回应。</span></h2>
          <RouterLink class="portal-button primary final-button" :to="primaryTarget">
            {{ primaryLabel }}<AppIcon name="arrow" :size="20" />
          </RouterLink>
        </div>
      </section>
    </main>

    <footer class="portal-footer content-width">
      <RouterLink class="footer-brand" to="/"><img src="/brand-logo.png" alt="" /><strong>伴学小叮当</strong></RouterLink>
      <p>Vue + Django 驱动的动态智能学习平台</p>
      <div><span :class="`footer-status ${liveStatus}`"><i />{{ statusLabel }}</span><span>© 2026</span></div>
    </footer>
  </div>
</template>

<style scoped>
.portal{--ink:#f5f7ff;--muted:#9ca6be;--line:rgba(255,255,255,.12);--violet:#8b7bff;--cyan:#65e5dd;--pointer-x:0;--pointer-y:0;--page-scroll:0;position:relative;overflow:hidden;min-height:100vh;color:var(--ink);background:#080a12;font-family:Inter,'SF Pro Display','PingFang SC','Microsoft YaHei',sans-serif}.portal::before{content:"";position:fixed;inset:0;pointer-events:none;z-index:0;background-image:linear-gradient(rgba(255,255,255,.025) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.025) 1px,transparent 1px);background-size:52px 52px;mask-image:linear-gradient(to bottom,#000,transparent 84%)}.portal::after{content:"";position:fixed;inset:0;z-index:20;pointer-events:none;opacity:.15;background:url("data:image/svg+xml,%3Csvg viewBox='0 0 180 180' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='.12'/%3E%3C/svg%3E")}.content-width,.portal-nav{width:min(1240px,calc(100% - 64px));margin-inline:auto;position:relative;z-index:2}.ambient{position:absolute;border-radius:50%;filter:blur(100px);pointer-events:none;opacity:.32}.ambient-a{width:540px;height:540px;top:-210px;right:-140px;background:#583de3;transform:translate(calc(var(--pointer-x) * -45px),calc(var(--pointer-y) * -45px))}.ambient-b{width:460px;height:460px;top:680px;left:-250px;background:#077a80;transform:translate(calc(var(--pointer-x) * 35px),calc(var(--pointer-y) * 35px))}.portal-nav{height:94px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--line)}.portal-brand{display:flex;align-items:center;gap:12px;color:inherit;text-decoration:none}.portal-brand>span:last-child{display:grid;gap:1px}.portal-brand strong{font-size:15px;letter-spacing:.04em}.portal-brand small{font-size:7px;letter-spacing:.22em;color:#778097}.brand-symbol{display:grid;place-items:center;width:38px;height:38px;border:1px solid rgba(255,255,255,.22);border-radius:12px;background:linear-gradient(145deg,rgba(139,123,255,.72),rgba(69,215,207,.28));box-shadow:inset 0 0 20px rgba(255,255,255,.09);font-weight:900}.nav-links{display:flex;align-items:center;gap:36px}.nav-links a{position:relative;color:#aeb6ca;text-decoration:none;font-size:12px}.nav-links a::after{content:"";position:absolute;left:0;right:100%;bottom:-8px;height:1px;background:var(--cyan);transition:right .25s}.nav-links a:hover{color:#fff}.nav-links a:hover::after{right:0}.nav-action{display:flex;align-items:center;gap:12px;padding:11px 13px 11px 17px;border:1px solid var(--line);border-radius:999px;color:#fff;text-decoration:none;font-size:12px;transition:.25s}.nav-action:hover{border-color:rgba(255,255,255,.34);background:rgba(255,255,255,.07)}.hero-section{position:relative;z-index:1;width:min(1240px,calc(100% - 64px));min-height:calc(100vh - 94px);margin:auto;display:grid;grid-template-columns:.86fr 1.14fr;gap:6vw;align-items:center;padding:70px 0 96px}.hero-copy{position:relative;z-index:4}.live-pill{width:max-content;display:flex;align-items:center;gap:9px;padding:8px 13px 8px 9px;border:1px solid var(--line);border-radius:999px;background:rgba(255,255,255,.04);color:#b4bdd0;font-size:10px;letter-spacing:.04em;backdrop-filter:blur(12px)}.live-pill>i,.footer-status i,.window-live i{width:7px;height:7px;border-radius:50%;background:#f0ad4e;box-shadow:0 0 10px currentColor}.live-pill>i.online,.footer-status.online i{background:#65e5a8}.live-pill>i.offline,.footer-status.offline i{background:#ff7285}.live-pill b{width:1px;height:12px;background:var(--line)}.hero-copy h1{margin:30px 0 25px;font-size:clamp(58px,6.6vw,104px);font-weight:650;line-height:.96;letter-spacing:-.075em}.hero-copy h1 span{color:transparent;background:linear-gradient(110deg,#fff 8%,#aca1ff 48%,#65e5dd 88%);background-clip:text;-webkit-background-clip:text}.hero-intro{max-width:590px;margin:0;color:#9ca6bb;font-size:16px;line-height:1.85}.hero-actions{display:flex;gap:12px;margin-top:35px}.portal-button{display:inline-flex;align-items:center;justify-content:center;gap:28px;min-height:54px;padding:0 22px;border:1px solid transparent;border-radius:999px;font-weight:700;font-size:12px;text-decoration:none;transition:transform .24s,box-shadow .24s,background .24s}.portal-button:hover{transform:translateY(-2px)}.portal-button.primary{color:#0a0c14;background:#fff;box-shadow:0 14px 45px rgba(255,255,255,.12)}.portal-button.primary:hover{box-shadow:0 18px 55px rgba(139,123,255,.24)}.portal-button.ghost{color:#dce1ed;border-color:var(--line);background:rgba(255,255,255,.035)}.down-arrow{font-size:15px}.hero-stage{position:relative;height:min(590px,64vh);min-height:490px;perspective:1200px;transform:translate(calc(var(--pointer-x) * -9px),calc(var(--pointer-y) * -8px))}.stage-glow{position:absolute;inset:22% 10%;border-radius:50%;background:radial-gradient(circle,#7764ee 0%,rgba(83,66,200,.55) 35%,transparent 70%);filter:blur(40px);opacity:.7}.orbit{position:absolute;left:50%;top:50%;border:1px solid rgba(166,155,255,.17);border-radius:50%;transform:translate(-50%,-50%) rotate(12deg)}.orbit-one{width:630px;height:410px}.orbit-two{width:520px;height:540px;transform:translate(-50%,-50%) rotate(55deg)}.workspace-window{position:absolute;z-index:2;inset:11% 3% 10% 5%;overflow:hidden;border:1px solid rgba(255,255,255,.18);border-radius:24px;background:rgba(17,20,34,.76);box-shadow:0 45px 100px rgba(0,0,0,.52),inset 0 1px rgba(255,255,255,.07);backdrop-filter:blur(24px);transform:rotateY(calc(var(--pointer-x) * 7deg)) rotateX(calc(var(--pointer-y) * -6deg)) rotateZ(-1.8deg);transition:transform .12s linear}.window-bar{height:52px;display:flex;align-items:center;justify-content:space-between;padding:0 17px;border-bottom:1px solid rgba(255,255,255,.08);color:#69728a;font-size:9px;letter-spacing:.08em}.window-dots{display:flex;gap:5px}.window-dots i{width:6px;height:6px;border-radius:50%;background:#34394b}.window-live{display:flex;align-items:center;gap:6px;color:#77d9b4}.window-live i{width:5px;height:5px;background:#65e5a8}.window-layout{display:grid;grid-template-columns:58px 1fr;height:calc(100% - 52px)}.mini-sidebar{display:flex;flex-direction:column;align-items:center;gap:24px;padding:17px 0;border-right:1px solid rgba(255,255,255,.07)}.mini-logo{display:grid;place-items:center;width:28px;height:28px;border-radius:9px;background:#7967e9;font-size:11px;font-weight:900}.mini-sidebar i{width:17px;height:17px;border-radius:5px;background:#24293a}.mini-sidebar i.active{background:linear-gradient(135deg,#8d7fff,#53d4d0);box-shadow:0 0 18px rgba(139,123,255,.4)}.window-content{padding:26px 24px}.window-heading{display:flex;align-items:center;justify-content:space-between;margin-bottom:20px;color:#fff;font-size:15px;font-weight:700}.window-heading small{color:#69738c;font-size:8px;font-weight:500}.mini-stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}.mini-stat{display:grid;grid-template-columns:auto 1fr;align-items:center;gap:7px;padding:12px 10px;border:1px solid rgba(255,255,255,.07);border-radius:11px;background:rgba(255,255,255,.025)}.mini-stat svg{grid-row:span 2}.mini-stat span{color:#747e95;font-size:7px}.mini-stat strong{font-size:15px}.mini-stat strong small{margin-left:2px;color:#707990;font-size:7px}.mini-stat.blue svg{color:#788cff}.mini-stat.violet svg{color:#b28dff}.mini-stat.orange svg{color:#ffb564}.mini-stat.green svg{color:#5bd9ae}.progress-panel{display:flex;align-items:center;justify-content:space-between;height:142px;margin-top:13px;padding:22px;border:1px solid rgba(255,255,255,.07);border-radius:14px;background:linear-gradient(115deg,rgba(118,92,235,.12),rgba(74,219,206,.035))}.progress-copy{display:grid;gap:8px}.progress-copy small{color:#727c94;font-size:8px}.progress-copy strong{max-width:140px;font-size:14px;line-height:1.4}.progress-ring{display:grid;place-items:center;width:83px;height:83px;border-radius:50%;background:conic-gradient(#74e1d8 0 72%,rgba(255,255,255,.08) 72%);animation:ring-spin 12s linear infinite}.progress-ring::before{content:"";position:absolute;width:68px;height:68px;border-radius:50%;background:#15192a}.progress-ring span{position:relative;z-index:1;color:#9ff3ec;font-size:21px}.activity-lines{display:grid;gap:9px;margin-top:20px}.activity-lines i{height:8px;border-radius:8px;background:linear-gradient(90deg,rgba(255,255,255,.08),rgba(255,255,255,.025))}.activity-lines i:nth-child(1){width:92%}.activity-lines i:nth-child(2){width:72%}.activity-lines i:nth-child(3){width:83%}.activity-lines i:nth-child(4){width:54%}.float-chip{position:absolute;z-index:4;display:flex;align-items:center;gap:8px;padding:11px 14px;border:1px solid rgba(255,255,255,.18);border-radius:12px;background:rgba(19,22,35,.78);box-shadow:0 20px 50px rgba(0,0,0,.35);backdrop-filter:blur(18px);font-size:9px;animation:float 5s ease-in-out infinite}.float-chip span{padding:4px 7px;border-radius:5px;color:#0a1615;background:#68e5c9;font-weight:800}.chip-top{right:-8px;top:6%}.chip-bottom{left:-6px;bottom:4%;animation-delay:-2.5s}.chip-bottom svg{color:#a795ff}.hero-foot{position:absolute;left:0;right:0;bottom:28px;display:flex;align-items:center;gap:15px;color:#657086;font-size:8px;letter-spacing:.18em}.hero-foot i{width:62px;height:1px;background:#394052}.hero-foot p{margin-left:auto;letter-spacing:.04em}.hero-enter{opacity:0;animation:hero-in .85s cubic-bezier(.2,.8,.2,1) forwards}.hero-enter-1{animation-delay:.1s}.hero-enter-2{animation-delay:.22s}.hero-enter-3{animation-delay:.36s}.hero-enter-4{animation-delay:.52s}.marquee-section{position:relative;z-index:2;overflow:hidden;padding:20px 0;border-block:1px solid var(--line);background:rgba(255,255,255,.025);transform:rotate(-1deg) scale(1.02)}.marquee-track{display:flex;width:max-content;animation:marquee 32s linear infinite}.marquee-track span{display:flex;align-items:center;gap:26px;padding-right:26px;color:#d8dbea;font-size:13px;letter-spacing:.08em;white-space:nowrap}.marquee-track i{width:5px;height:5px;border-radius:50%;background:var(--violet);box-shadow:0 0 12px var(--violet)}.story-section{padding-top:170px;padding-bottom:170px}.section-lead{display:grid;grid-template-columns:1fr 2fr .85fr;align-items:start;gap:50px}.section-lead>p,.section-index{margin:8px 0 0;color:#7e879d;font-size:10px;letter-spacing:.12em;text-transform:uppercase}.section-lead>p span,.section-index span{color:var(--cyan);margin-right:12px}.section-lead h2,.journey-intro h2,.architecture-head h2{margin:0;font-size:clamp(42px,5.2vw,74px);line-height:1.04;letter-spacing:-.06em;font-weight:580}.section-lead h2 em{color:#737b91;font-style:normal}.lead-side{display:flex;gap:14px;color:#8d96aa;font-size:12px;line-height:1.75}.lead-side i{flex:0 0 26px;height:1px;margin-top:10px;background:#5e667a}.lead-side p{margin:0}.bento-grid{display:grid;grid-template-columns:1.35fr .65fr;gap:16px;margin-top:80px}.bento-card{position:relative;overflow:hidden;min-height:360px;padding:24px;border:1px solid var(--line);border-radius:24px;background:#10131d;transition:transform .35s,border-color .35s}.bento-card:hover{transform:translateY(-6px);border-color:rgba(255,255,255,.24)}.bento-main{grid-row:span 2;min-height:740px;background:radial-gradient(circle at 55% 36%,rgba(85,202,196,.13),transparent 34%),#0f131d}.bento-purple{background:radial-gradient(circle at 90% 10%,rgba(129,101,236,.28),transparent 50%),#131320}.bento-light{color:#151724;background:#e9ebf4}.card-number{position:absolute;top:25px;right:26px;color:#626b81;font-size:8px;letter-spacing:.15em}.bento-light .card-number{color:#9298a8}.card-copy{position:absolute;z-index:2;left:28px;right:28px;bottom:30px}.card-copy>span{color:var(--cyan);font-size:9px;letter-spacing:.15em;text-transform:uppercase}.bento-light .card-copy>span{color:#6454d9}.card-copy h3{max-width:520px;margin:10px 0;font-size:clamp(22px,2.6vw,36px);line-height:1.16;letter-spacing:-.04em}.card-copy p{max-width:520px;margin:0;color:#8992a6;font-size:12px;line-height:1.8}.bento-light .card-copy p{color:#697184}.network-visual{position:absolute;left:50%;top:43%;width:410px;height:410px;transform:translate(-50%,-50%)}.network-core{position:absolute;z-index:3;left:50%;top:50%;display:grid;place-items:center;width:112px;height:112px;border:1px solid rgba(108,225,216,.42);border-radius:36px;color:#071513;background:linear-gradient(145deg,#b7fff8,#54d0cb);box-shadow:0 0 80px rgba(84,208,203,.22);font-size:34px;font-weight:900;transform:translate(-50%,-50%)}.network-visual::before,.network-visual::after{content:"";position:absolute;inset:35px;border:1px solid rgba(255,255,255,.09);border-radius:50%;animation:ring-spin 24s linear infinite}.network-visual::after{inset:100px;animation-direction:reverse;animation-duration:16s}.node{position:absolute;z-index:2;padding:9px 13px;border:1px solid rgba(255,255,255,.14);border-radius:999px;background:#181c29;color:#b8c0d2;font-size:9px;box-shadow:0 12px 28px rgba(0,0,0,.3)}.node-a{left:2%;top:25%}.node-b{right:0;top:23%}.node-c{left:7%;bottom:19%}.node-d{right:4%;bottom:18%}.line{position:absolute;left:50%;top:50%;width:145px;height:1px;background:linear-gradient(90deg,rgba(101,229,221,.7),transparent);transform-origin:left}.line-a{transform:rotate(205deg)}.line-b{transform:rotate(-27deg)}.line-c{transform:rotate(151deg)}.line-d{transform:rotate(29deg)}.signal-visual{position:absolute;left:28px;right:28px;top:78px;height:105px;display:flex;align-items:end;gap:10px}.signal-visual i{flex:1;border-radius:9px 9px 3px 3px;background:linear-gradient(to top,#6656ca,#9d8cff);animation:signal 2.2s ease-in-out infinite}.signal-visual i:nth-child(1){height:32%;animation-delay:-.8s}.signal-visual i:nth-child(2){height:58%;animation-delay:-.4s}.signal-visual i:nth-child(3){height:42%;animation-delay:-1.1s}.signal-visual i:nth-child(4){height:88%;animation-delay:-.2s}.signal-visual i:nth-child(5){height:70%;animation-delay:-.65s}.role-orbit{position:absolute;top:85px;left:28px;right:28px;display:flex;align-items:center;justify-content:center;gap:15px}.role-orbit span{display:grid;place-items:center;width:92px;height:92px;border:1px solid rgba(20,22,35,.15);border-radius:50%;font-size:13px;font-weight:800}.role-orbit span:last-child{color:#fff;background:#191c28}.role-orbit b{color:#7666e7;font-weight:400}.journey-section{position:relative;z-index:2;padding:150px 0;background:#ebeef4;color:#171923}.journey-layout{display:grid;grid-template-columns:.65fr 1.35fr;gap:8vw;align-items:start}.journey-intro{position:sticky;top:60px}.journey-intro h2{margin-top:22px;font-size:clamp(39px,4.6vw,66px)}.journey-switch{width:max-content;display:flex;gap:4px;margin-top:44px;padding:5px;border:1px solid #d4d7e1;border-radius:999px;background:#e2e5ec}.journey-switch button{border:0;border-radius:999px;padding:10px 17px;color:#747c8f;background:transparent;font-size:11px}.journey-switch button.active{color:#fff;background:#171923;box-shadow:0 8px 20px rgba(20,23,34,.15)}.journey-panel{position:relative;overflow:hidden;min-height:660px;border-radius:28px;color:#fff;background:#151724;transition:background .4s}.journey-panel.student{background:#102322}.journey-panel::after{content:"";position:absolute;inset:0;background:radial-gradient(circle at 80% 45%,rgba(128,105,239,.3),transparent 38%);transition:background .4s}.journey-panel.student::after{background:radial-gradient(circle at 80% 45%,rgba(59,212,193,.27),transparent 38%)}.journey-panel-copy{position:relative;z-index:3;width:56%;padding:54px 0 48px 52px;animation:copy-in .45s ease both}.journey-panel-copy>p{color:#8f82ef;font-size:9px;letter-spacing:.14em}.journey-panel.student .journey-panel-copy>p{color:#5ad9c8}.journey-panel-copy h3{margin:20px 0 17px;font-size:clamp(29px,3vw,45px);line-height:1.12;letter-spacing:-.045em}.journey-description{color:#929bad;font-size:12px;line-height:1.8}.journey-panel-copy ul{list-style:none;margin:38px 0 32px;padding:0;border-top:1px solid rgba(255,255,255,.1)}.journey-panel-copy li{display:flex;gap:14px;padding:17px 0;border-bottom:1px solid rgba(255,255,255,.1);font-size:11px}.journey-panel-copy li span{color:#777f92;font-size:9px}.journey-link{display:inline-flex;align-items:center;gap:20px;color:#fff;text-decoration:none;font-size:11px}.journey-art{position:absolute;z-index:2;right:0;top:0;width:47%;height:100%}.art-label{position:absolute;right:-18px;top:80px;color:rgba(255,255,255,.035);font-size:88px;font-weight:900;letter-spacing:-.08em;writing-mode:vertical-rl}.art-disc{position:absolute;left:46%;top:47%;display:grid;place-items:center;width:210px;height:210px;border:1px solid rgba(255,255,255,.15);border-radius:50%;background:radial-gradient(circle at 34% 28%,#9d8df3,#392b7e 62%,#151724 63%);box-shadow:0 30px 70px rgba(0,0,0,.35);transform:translate(-50%,-50%);animation:disc-float 6s ease-in-out infinite}.student .art-disc{background:radial-gradient(circle at 34% 28%,#70e1ce,#1b6b63 62%,#102322 63%)}.art-disc strong{font-size:50px}.art-disc i{position:absolute;width:9px;height:9px;border-radius:50%;background:#fff}.art-disc i:nth-child(2){top:-22px}.art-disc i:nth-child(3){right:-17px;bottom:34px}.art-disc i:nth-child(4){left:-9px;bottom:8px}.art-card{position:absolute;padding:11px 14px;border:1px solid rgba(255,255,255,.14);border-radius:10px;background:rgba(255,255,255,.08);backdrop-filter:blur(10px);font-size:9px}.art-card-a{left:0;top:23%}.art-card-b{right:8%;bottom:20%}.architecture-section{padding-top:170px;padding-bottom:170px}.architecture-head{display:grid;grid-template-columns:.55fr 1fr;gap:8vw}.architecture-head h2{font-size:clamp(45px,5vw,72px)}.flow-map{display:grid;grid-template-columns:1fr 150px 1fr 150px 1fr;align-items:center;margin-top:90px}.flow-node{min-height:190px;display:flex;flex-direction:column;justify-content:center;padding:28px;border:1px solid var(--line);border-radius:20px;background:rgba(255,255,255,.025);transition:.3s}.flow-node:hover{transform:translateY(-5px);border-color:rgba(101,229,221,.34)}.flow-node.center{background:linear-gradient(145deg,rgba(124,102,237,.18),rgba(255,255,255,.02))}.flow-node small{color:#6f788e;font-size:9px}.flow-node strong{margin:14px 0 23px;font-size:28px;letter-spacing:-.04em}.flow-node span{color:#9aa3b7;font-size:10px}.flow-path{display:flex;align-items:center;color:#696f84;font-size:7px}.flow-path i{flex:1;height:1px;background:linear-gradient(90deg,rgba(139,123,255,.2),rgba(101,229,221,.8));position:relative;overflow:hidden}.flow-path i::after{content:"";position:absolute;width:20px;height:1px;background:#fff;animation:data-flow 2s linear infinite}.flow-path span{padding:0 7px}.architecture-note{margin:50px 0 0;text-align:center;color:#727b91;font-size:11px}.final-section{position:relative;overflow:hidden;min-height:720px;display:grid;place-items:center;border-block:1px solid var(--line);background:radial-gradient(circle at 50% 50%,rgba(95,74,210,.25),transparent 42%)}.final-section::before{content:"";position:absolute;width:760px;height:760px;border:1px solid rgba(255,255,255,.08);border-radius:50%}.final-section::after{content:"";position:absolute;width:520px;height:520px;border:1px solid rgba(255,255,255,.08);border-radius:50%}.final-orbit{position:absolute;width:900px;height:360px;border:1px solid rgba(110,226,217,.18);border-radius:50%;transform:rotate(-18deg)}.final-orbit i{position:absolute;width:8px;height:8px;border-radius:50%;background:var(--cyan);box-shadow:0 0 16px var(--cyan)}.final-orbit i:nth-child(1){left:15%;top:8%}.final-orbit i:nth-child(2){right:9%;top:35%}.final-orbit i:nth-child(3){left:42%;bottom:-4px}.final-copy{z-index:3;text-align:center}.final-copy>p{color:#868fa5;font-size:10px;letter-spacing:.16em}.final-copy h2{margin:26px 0 40px;font-size:clamp(59px,8vw,115px);line-height:.92;letter-spacing:-.075em}.final-copy h2 span{color:transparent;background:linear-gradient(100deg,#a398ff,#66e5dd);background-clip:text;-webkit-background-clip:text}.final-button{gap:45px;margin:auto}.portal-footer{min-height:125px;display:flex;align-items:center;justify-content:space-between;color:#687187;font-size:9px}.footer-brand{display:flex;align-items:center;gap:10px;color:#e2e5ee;text-decoration:none}.footer-brand span{display:grid;place-items:center;width:29px;height:29px;border:1px solid var(--line);border-radius:9px}.portal-footer>div{display:flex;gap:18px}.footer-status{display:flex;align-items:center;gap:7px}.footer-status i{width:5px;height:5px}
.brand-symbol{display:block;width:42px;height:42px;border:0;border-radius:0;background:none;box-shadow:none;object-fit:contain;filter:drop-shadow(0 8px 16px rgba(101,229,221,.18))}.mini-logo{display:block;padding:0;border-radius:0;background:none;object-fit:contain}.network-core img{width:88px;height:88px;object-fit:contain;filter:drop-shadow(0 14px 24px rgba(14,45,87,.2))}.footer-brand img{display:block;width:32px;height:32px;object-fit:contain}
[data-reveal]{opacity:0;transform:translateY(34px);animation:reveal-fallback .8s 1s forwards;transition:opacity .8s ease,transform .8s cubic-bezier(.2,.8,.2,1)}[data-reveal].is-visible{opacity:1;transform:none;animation:none}.bento-grid [data-reveal]:nth-child(2){transition-delay:.1s}.bento-grid [data-reveal]:nth-child(3){transition-delay:.18s}
@keyframes reveal-fallback{to{opacity:1;transform:none}}@keyframes hero-in{from{opacity:0;transform:translateY(22px)}to{opacity:1;transform:none}}@keyframes float{50%{transform:translateY(-10px)}}@keyframes ring-spin{to{transform:rotate(360deg)}}@keyframes marquee{to{transform:translateX(-50%)}}@keyframes signal{50%{filter:brightness(1.4);transform:scaleY(.85);transform-origin:bottom}}@keyframes copy-in{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:none}}@keyframes disc-float{50%{transform:translate(-50%,-54%) rotate(5deg)}}@keyframes data-flow{from{left:-20px}to{left:100%}}
@media(max-width:1050px){.hero-section{grid-template-columns:1fr;min-height:auto;padding-top:90px}.hero-copy{max-width:760px}.hero-stage{height:600px}.hero-foot{display:none}.section-lead{grid-template-columns:1fr 2.3fr}.lead-side{grid-column:2}.journey-layout{grid-template-columns:1fr}.journey-intro{position:relative;top:auto}.flow-map{grid-template-columns:1fr 90px 1fr 90px 1fr}}
@media(max-width:760px){.content-width,.portal-nav,.hero-section{width:min(100% - 32px,1240px)}.portal-nav{height:76px}.portal-brand small,.nav-links{display:none}.hero-section{padding:70px 0 90px}.hero-copy h1{font-size:clamp(53px,16vw,77px)}.hero-intro{font-size:14px}.hero-actions{align-items:stretch;flex-direction:column}.portal-button{width:100%}.hero-stage{height:430px;min-height:430px;margin-top:30px}.workspace-window{inset:6% 0}.window-content{padding:20px 14px}.mini-stats{grid-template-columns:repeat(2,1fr)}.progress-panel{height:110px}.activity-lines{display:none}.orbit-one{width:440px;height:300px}.orbit-two{width:380px;height:410px}.float-chip{display:none}.story-section,.architecture-section{padding-top:110px;padding-bottom:110px}.section-lead{display:block}.section-lead h2{margin-top:24px}.lead-side{margin-top:30px}.bento-grid{grid-template-columns:1fr;margin-top:55px}.bento-main{min-height:610px;grid-row:auto}.network-visual{width:330px;height:330px;top:42%}.bento-card{min-height:340px}.journey-section{padding:110px 0}.journey-panel{min-height:760px}.journey-panel-copy{width:auto;padding:40px 30px}.journey-art{left:0;right:0;top:auto;bottom:0;width:100%;height:310px}.art-label{display:none}.art-disc{width:170px;height:170px}.architecture-head{display:block}.architecture-head h2{margin-top:24px}.flow-map{grid-template-columns:1fr;margin-top:55px}.flow-path{height:70px;flex-direction:column}.flow-path i{width:1px;background:linear-gradient(rgba(139,123,255,.2),rgba(101,229,221,.8))}.flow-path span{padding:6px}.final-section{min-height:610px}.final-copy h2{font-size:clamp(57px,17vw,84px)}.portal-footer{padding:30px 0;align-items:flex-start;gap:22px;flex-direction:column}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.hero-enter,[data-reveal]{opacity:1;transform:none;animation:none;transition:none}.marquee-track,.progress-ring,.float-chip,.signal-visual i,.art-disc,.flow-path i::after{animation:none}.workspace-window{transform:rotateZ(-1deg)}}
</style>
