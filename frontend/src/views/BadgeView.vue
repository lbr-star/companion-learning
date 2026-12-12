<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import AppShell from '../components/AppShell.vue'
import { badgeApi, type BadgeDefinition, type ClassBadgeOverview, type StudentBadgeOverview } from '../api/badges'
import { learningApi, type LearningClass, type KnowledgePoint } from '../api/learning'
import { ApiError } from '../api/client'
import { useAuthStore } from '../stores/auth'
import attendanceIcon from '../assets/badges/attendance-achiever.png'
import previewIcon from '../assets/badges/preview-pioneer.png'
import questionIcon from '../assets/badges/inquisitive-learner.png'
import codingIcon from '../assets/badges/coding-helper.png'
import preprocessingIcon from '../assets/badges/preprocessing-engineer.png'
import featureIcon from '../assets/badges/feature-engineering-expert.png'
import algorithmIcon from '../assets/badges/algorithm-achiever.png'
import starIcon from '../assets/badges/learning-companion-star.png'

const auth = useAuthStore()
const isManager = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'teacher')
const icons: Record<string, string> = {
  attendance_achiever: attendanceIcon, preview_pioneer: previewIcon,
  inquisitive_learner: questionIcon, coding_helper: codingIcon,
  preprocessing_engineer: preprocessingIcon, feature_engineering_expert: featureIcon,
  algorithm_achiever: algorithmIcon, learning_companion_star: starIcon,
}
const loading = ref(true)
const classLoading = ref(false)
const saving = ref(false)
const error = ref('')
const message = ref('')
const mine = ref<StudentBadgeOverview | null>(null)
const definitions = ref<BadgeDefinition[]>([])
const classes = ref<LearningClass[]>([])
const classData = ref<ClassBadgeOverview | null>(null)
const selectedClass = ref(0)
const selectedCourse = ref(0)
const now = new Date()
const selectedDate = ref(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`)
const dateInput = ref(selectedDate.value)
const points = ref<KnowledgePoint[]>([])
const showAward = ref(false)
const form = reactive({ student_id: 0, code: 'inquisitive_learner', course_id: 0, knowledge_point_id: 0, reason: '', award_date: selectedDate.value })

const chosenCourse = computed(() => classData.value?.courses.find((item) => item.id === form.course_id))
const progress = computed(() => mine.value ? Math.round(mine.value.distinct_base_count / mine.value.collection_target * 100) : 0)

function dateText(value: string) { return new Date(value).toLocaleString('zh-CN', { hour12: false }) }
function fail(exc: unknown) { error.value = exc instanceof ApiError ? exc.message : '操作失败，请稍后重试' }

async function load() {
  loading.value = true; error.value = ''
  try {
    definitions.value = await badgeApi.definitions()
    if (isManager.value) {
      classes.value = (await learningApi.classes()).items
      if (!selectedClass.value && classes.value.length) selectedClass.value = classes.value[0].id
      if (selectedClass.value) await loadClass()
    } else mine.value = await badgeApi.mine()
  } catch (exc) { fail(exc) }
  finally { loading.value = false }
}

async function loadClass() {
  if (!selectedClass.value) return
  classLoading.value = true; error.value = ''
  try {
    classData.value = await badgeApi.classOverview(selectedClass.value, selectedDate.value, selectedCourse.value || undefined)
    if (selectedCourse.value && !classData.value.courses.some((item) => item.id === selectedCourse.value)) selectedCourse.value = 0
  } catch (exc) { fail(exc) }
  finally { classLoading.value = false }
}

async function searchByDate() {
  if (!dateInput.value) { error.value = '请选择要查询的日期'; return }
  selectedDate.value = dateInput.value
  await loadClass()
}

async function searchToday() {
  dateInput.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
  await searchByDate()
}

function openAward(studentId: number) {
  const fallbackCourse = selectedCourse.value || classData.value?.courses[0]?.id || 0
  Object.assign(form, { student_id: studentId, code: 'inquisitive_learner', course_id: fallbackCourse, knowledge_point_id: 0, reason: '', award_date: selectedDate.value })
  showAward.value = true
}

async function loadPoints() {
  points.value = []
  form.knowledge_point_id = 0
  if (form.course_id) {
    try { points.value = (await learningApi.knowledgePoints(form.course_id)).items }
    catch (exc) { fail(exc) }
  }
}

async function award() {
  saving.value = true; error.value = ''; message.value = ''
  try {
    const result = await badgeApi.manualAward({ ...form, class_id: selectedClass.value })
    message.value = result.created ? '奖章已补发并计入学生历史记录。' : '该学生在当前规则范围内已获得此奖章，未重复发放。'
    showAward.value = false
    await loadClass()
  } catch (exc) { fail(exc) }
  finally { saving.value = false }
}

async function revoke(id: number) {
  const reason = window.prompt('请输入撤销理由（会保留在审计记录中）')?.trim()
  if (!reason) return
  try { await badgeApi.revoke(id, reason); message.value = '奖章已撤销，历史审计信息已保留。'; await loadClass() }
  catch (exc) { fail(exc) }
}

watch([selectedClass, selectedCourse], () => { if (isManager.value) void loadClass() })
watch(() => form.course_id, () => void loadPoints())
onMounted(load)
</script>

<template>
  <AppShell :title="isManager ? '班级奖章' : '我的奖章'" :subtitle="isManager ? '查看自动发放结果并处理特殊情况' : '每天都有新的开始，每一次努力都会被记录'">
    <p v-if="error" class="notice error">{{ error }}</p>
    <p v-if="message" class="notice success">{{ message }}</p>
    <div v-if="loading" class="card empty">正在整理奖章记录…</div>

    <template v-else-if="!isManager && mine">
      <section class="hero card">
        <div><p class="eyebrow">MY HONOR WALL</p><h2>{{ mine.tier.title }} · 已收集 {{ mine.distinct_base_count }}/{{ mine.collection_target }}</h2><p>累计获得 <strong>{{ mine.total_count }}</strong> 枚奖章，积累 <strong>{{ mine.total_points }}</strong> 分荣誉积分。</p><div class="progress"><i :style="{ width: `${progress}%` }" /></div></div>
        <img :src="starIcon" alt="伴学之星" />
      </section>
      <section class="badge-grid">
        <article v-for="badge in mine.badges" :key="badge.code" class="badge-card card" :class="{ locked: !badge.count }">
          <span v-if="badge.daily" class="daily-state" :class="{ earned: badge.earned_today }">{{ badge.earned_today ? '今日已获得' : '今日待解锁' }}</span>
          <img :src="icons[badge.code]" :alt="badge.title" />
          <h3>{{ badge.title }}</h3><p>{{ badge.description }}</p>
          <footer><strong>累计 {{ badge.count }} 枚</strong><span>+{{ badge.points }} 分/次</span></footer>
        </article>
      </section>
      <section class="card history"><header><div><p class="eyebrow">AWARD HISTORY</p><h2>获得记录</h2></div><span>保留日期、课程和获得原因</span></header>
        <div class="timeline"><article v-for="item in mine.history" :key="item.id"><img :src="icons[item.code]" alt="" /><div><strong>{{ item.title }}</strong><p>{{ item.source_label }}</p><small>{{ item.course_name || '综合成长' }}<template v-if="item.knowledge_point_title"> · {{ item.knowledge_point_title }}</template></small></div><time>{{ dateText(item.awarded_at) }}</time></article><p v-if="!mine.history.length" class="empty">完成学习任务后，第一枚奖章会出现在这里。</p></div>
      </section>
    </template>

    <template v-else-if="isManager">
      <form class="card filters" @submit.prevent="searchByDate"><label>班级<select v-model.number="selectedClass"><option v-for="item in classes" :key="item.id" :value="item.id">{{ item.name }}</option></select></label><label>课程<select v-model.number="selectedCourse"><option :value="0">全部课程</option><option v-for="item in classData?.courses || []" :key="item.id" :value="item.id">{{ item.code }} · {{ item.name }}</option></select></label><label>查询日期<input v-model="dateInput" type="date" required /></label><div class="filter-actions"><button class="button primary" :disabled="classLoading">{{ classLoading ? '查询中…' : '查询' }}</button><button type="button" class="button" :disabled="classLoading" @click="searchToday">查看今天</button></div></form>
      <section class="card roster"><header><div><p class="eyebrow">CLASS HONOR</p><h2>{{ classData?.class.name || '班级' }}奖章台账</h2></div><span v-if="classData">查询日期：{{ classData.date }} · 奖章按规则自动发放，教师可处理特殊情况</span></header>
        <div v-if="classLoading" class="query-loading">正在查询 {{ dateInput }} 的奖章记录…</div><div v-else class="table-wrap"><table><thead><tr><th>学生</th><th>该日获得</th><th>累计奖章</th><th>积分</th><th>收集阶段</th><th>操作</th></tr></thead><tbody><tr v-for="row in classData?.rows || []" :key="row.student_id"><td><strong>{{ row.student_name }}</strong><small>{{ row.student_number }}</small></td><td><div v-if="row.today_awards.length" class="mini-awards"><button v-for="awardItem in row.today_awards" :key="awardItem.id" type="button" :title="`${awardItem.source_label}（点击撤销）`" @click="revoke(awardItem.id)"><img :src="icons[awardItem.code]" alt="" /><span>{{ awardItem.title }}</span></button></div><span v-else class="muted">该日暂无</span></td><td>{{ row.total_count }} 枚</td><td>{{ row.total_points }} 分</td><td><b :class="`tier ${row.tier.code}`">{{ row.tier.title }}</b><small>{{ row.distinct_base_count }}/7 类</small></td><td><button class="button primary compact" @click="openAward(row.student_id)">补发奖章</button></td></tr><tr v-if="!classData?.rows.length"><td colspan="6" class="empty">当前班级暂无在读学生。</td></tr></tbody></table></div>
      </section>
    </template>

    <div v-if="showAward" class="modal-backdrop" @click.self="showAward = false"><form class="modal card" @submit.prevent="award"><header><div><p class="eyebrow">MANUAL ADJUSTMENT</p><h2>教师补发奖章</h2></div><button type="button" @click="showAward = false">×</button></header><label>奖章<select v-model="form.code" required><option v-for="item in definitions.filter((badge) => badge.code !== 'learning_companion_star')" :key="item.code" :value="item.code">{{ item.title }} · {{ item.description }}</option></select></label><label>课程<select v-model.number="form.course_id" required><option :value="0" disabled>请选择</option><option v-for="item in classData?.courses || []" :key="item.id" :value="item.id">{{ item.name }}</option></select></label><label>知识点（可选）<select v-model.number="form.knowledge_point_id"><option :value="0">不关联</option><option v-for="item in points" :key="item.id" :value="item.id">{{ item.code }} · {{ item.title }}</option></select></label><label>归属日期<input v-model="form.award_date" type="date" required /></label><label>补发理由<textarea v-model="form.reason" required maxlength="240" placeholder="例如：系统异常期间未能自动记录" /></label><small>正常情况下奖章会自动发放；这里只用于特殊情况补发。同一学生、同一课程、同一天的日常奖章不会重复计数。</small><footer><button type="button" class="button ghost" @click="showAward = false">取消</button><button class="button primary" :disabled="saving || !chosenCourse">{{ saving ? '发放中…' : '确认补发' }}</button></footer></form></div>
  </AppShell>
</template>

<style scoped>
.notice{margin:0 0 16px;padding:12px 15px;border-radius:10px}.notice.error{color:#a62b3a;background:#fff0f2}.notice.success{color:#087b68;background:#e9fbf6}.card{border:1px solid #e5eaf2;border-radius:18px;background:#fff;box-shadow:0 12px 32px rgba(26,39,72,.06)}.empty{padding:28px;text-align:center;color:#7a8799}.eyebrow{margin:0 0 7px;color:#0c9b87;font-size:11px;font-weight:800;letter-spacing:.12em}.hero{display:flex;align-items:center;justify-content:space-between;padding:26px 34px;overflow:hidden;background:linear-gradient(135deg,#102044,#183a66 72%,#0c8d82);color:#fff}.hero h2{margin:0 0 8px;font-size:28px}.hero p{color:#d5dfef}.hero strong{color:#71ead3}.hero img{width:170px;height:170px;object-fit:contain;filter:drop-shadow(0 15px 25px rgba(0,0,0,.28))}.progress{width:min(520px,60vw);height:8px;border-radius:99px;background:rgba(255,255,255,.14);overflow:hidden}.progress i{display:block;height:100%;border-radius:inherit;background:linear-gradient(90deg,#51d8c1,#f4c760)}.badge-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin:20px 0}.badge-card{position:relative;padding:18px;text-align:center}.badge-card.locked img{filter:grayscale(.9);opacity:.36}.badge-card img{width:112px;height:112px;object-fit:contain}.badge-card h3{margin:5px 0;font-size:16px;color:#18233a}.badge-card p{min-height:36px;margin:0;color:#79869a;font-size:12px}.badge-card footer{display:flex;justify-content:space-between;margin-top:15px;padding-top:12px;border-top:1px solid #edf0f5;font-size:11px}.badge-card footer span{color:#0c987f}.daily-state{position:absolute;top:12px;right:12px;padding:5px 7px;border-radius:99px;color:#8d6c27;background:#fff7df;font-size:9px}.daily-state.earned{color:#087b68;background:#e7faf5}.history{padding:24px}.history>header,.roster>header,.modal>header{display:flex;align-items:flex-start;justify-content:space-between}.history h2,.roster h2,.modal h2{margin:0;color:#17223a}.history header>span,.roster header>span{color:#8894a7;font-size:11px}.timeline article{display:grid;grid-template-columns:52px 1fr auto;gap:13px;align-items:center;padding:14px 0;border-bottom:1px solid #edf0f4}.timeline img{width:50px;height:50px;object-fit:contain}.timeline strong{color:#22304b}.timeline p{margin:3px 0;color:#5f6d82;font-size:12px}.timeline small,.timeline time{color:#98a2b2;font-size:10px}.filters{display:flex;gap:16px;padding:18px;margin-bottom:18px}.filters label,.modal label{display:grid;gap:6px;color:#5d6a7f;font-size:12px}.filters label{min-width:210px}.filters select,.filters input,.modal select,.modal input,.modal textarea{min-height:40px;padding:8px 10px;border:1px solid #dce2ec;border-radius:9px;background:#fff}.roster{padding:24px}.table-wrap{margin-top:18px;overflow:auto}table{width:100%;border-collapse:collapse}th,td{padding:13px 10px;border-bottom:1px solid #edf0f4;text-align:left;font-size:12px}th{color:#7d899a;font-size:10px}td>strong,td>small{display:block}td>small{margin-top:3px;color:#98a2b2}.muted{color:#a1a9b7}.mini-awards{display:flex;flex-wrap:wrap;gap:6px}.mini-awards button{display:flex;align-items:center;gap:5px;padding:4px 7px;border:1px solid #e5e9f0;border-radius:99px;background:#fff;color:#35445d;font-size:10px}.mini-awards img{width:25px;height:25px;object-fit:contain}.tier{display:inline-flex;padding:4px 8px;border-radius:99px;font-size:10px}.tier.copper{color:#8a4c25;background:#f7e4d6}.tier.silver{color:#596778;background:#e9eef3}.tier.gold{color:#8b6512;background:#fff0bd}.button{min-height:38px;padding:0 15px;border:1px solid #dce2eb;border-radius:9px;background:#fff;font-weight:700}.button.primary{border-color:#17365e;color:#fff;background:#17365e}.button.compact{min-height:32px;padding:0 10px;font-size:11px}.button:disabled{opacity:.5}.modal-backdrop{position:fixed;inset:0;z-index:100;display:grid;place-items:center;padding:20px;background:rgba(12,20,38,.55);backdrop-filter:blur(5px)}.modal{display:grid;gap:15px;width:min(580px,100%);padding:24px}.modal header>button{border:0;background:transparent;font-size:26px}.modal textarea{min-height:95px;resize:vertical}.modal>small{color:#8591a3}.modal footer{display:flex;justify-content:flex-end;gap:10px}@media(max-width:1100px){.badge-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:700px){.hero{padding:22px}.hero img{width:100px;height:100px}.hero h2{font-size:21px}.badge-grid{grid-template-columns:1fr}.filters{display:grid}.timeline article{grid-template-columns:44px 1fr}.timeline time{grid-column:2}.history>header,.roster>header{display:block}.history header>span,.roster header>span{display:block;margin-top:5px}}
.filters{align-items:end}.filter-actions{display:flex;gap:8px}.query-loading{margin-top:18px;padding:28px;border-radius:12px;color:#68758a;background:#f7f9fc;text-align:center}
@media(max-width:700px){.filter-actions{display:grid;grid-template-columns:1fr 1fr}}
</style>
