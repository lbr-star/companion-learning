<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import AppShell from '../components/AppShell.vue'
import { learningApi, type Course, type LearningClass } from '../api/learning'
import { homeworkApi, type Assignment } from '../api/homework'
import { practiceApi, type Practice } from '../api/practice'
import { prestudyApi, type PreviewTask } from '../api/prestudy'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const errorMessage = ref('')
const loading = ref(true)
const classes = ref<LearningClass[]>([])
const courses = ref<Course[]>([])
const assignments = ref<Assignment[]>([])
const practices = ref<Practice[]>([])
const previewTasks = ref<PreviewTask[]>([])
const classCount = ref(0)
const courseCount = ref(0)
const isManager = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'teacher')
const roleName = { admin: '管理员', teacher: '教师', student: '学生' }
const pendingAssignments = computed(() => isManager.value ? assignments.value.filter((item) => item.status === 'published').length : assignments.value.filter((item) => item.can_submit).length)
const pendingPractices = computed(() => isManager.value ? practices.value.filter((item) => item.status === 'published').length : practices.value.filter((item) => item.can_attempt).length)
const pendingPreviews = computed(() => isManager.value ? previewTasks.value.filter((item) => item.status === 'published').length : previewTasks.value.filter((item) => item.can_update && item.my_record?.status !== 'completed').length)
const modules = computed(() => isManager.value ? [
  ...(auth.user?.role === 'admin' ? [{ to: '/manage/teachers/', title: '教师审核', description: '查看教师注册申请并审核启用账号', icon: 'users', tone: 'violet', metric: '待审核申请' }] : []),
  { to: '/analytics/', title: '学情分析', description: '汇总作业、练习、考勤与评价数据', icon: 'analytics', tone: 'blue', metric: '实时学习画像' },
  { to: '/manage/classes/', title: '班级管理', description: '创建班级、分配教师并查看学生规模', icon: 'class', tone: 'blue', metric: `${classCount.value} 个班级` },
  { to: '/manage/students/', title: '学生账号', description: '创建、导入、启停学生和重置密码', icon: 'users', tone: 'violet', metric: '账号与归属' },
  { to: '/manage/courses/', title: '课程内容', description: '维护课程、授课班级与知识点', icon: 'course', tone: 'cyan', metric: `${courseCount.value} 门课程` },
  { to: '/attendance/', title: '课堂考勤', description: '开放签到、处理请假并完成缺勤结算', icon: 'attendance', tone: 'blue', metric: '签到与请假' },
  { to: '/prestudy/', title: '预习数据', description: '发布课前任务、查看进度并导出班级数据', icon: 'prestudy', tone: 'cyan', metric: `${pendingPreviews.value} 个进行中` },
  { to: '/homework/', title: '作业与批改', description: '发布作业并跟踪提交、评分与反馈', icon: 'homework', tone: 'amber', metric: `${pendingAssignments.value} 个进行中` },
  { to: '/practice/', title: '练习与闯关', description: '配置题目、自动判分并查看班级统计', icon: 'practice', tone: 'green', metric: `${pendingPractices.value} 个进行中` },
  { to: '/evaluation/', title: '学生评价', description: '配置评价维度并记录学生成长反馈', icon: 'evaluation', tone: 'violet', metric: '多维评价' },
  { to: '/ai/', title: 'AI 教学助手', description: '依据课程知识生成解释与教学建议', icon: 'ai', tone: 'cyan', metric: '课程智能问答' },
] : [
  { to: '/analytics/', title: '我的学情', description: '查看完成率、掌握度与个性化建议', icon: 'analytics', tone: 'blue', metric: '成长数据' },
  { to: '/prestudy/', title: '我的预习', description: '完成课前学习并同步笔记和疑问', icon: 'prestudy', tone: 'cyan', metric: `${pendingPreviews.value} 个待完成` },
  { to: '/homework/', title: '我的作业', description: '查看要求、提交答案和教师反馈', icon: 'homework', tone: 'violet', metric: `${pendingAssignments.value} 个待完成` },
  { to: '/practice/', title: '练习闯关', description: '完成课堂练习并即时查看判分解析', icon: 'practice', tone: 'green', metric: `${pendingPractices.value} 个可挑战` },
  { to: '/attendance/', title: '我的考勤', description: '按时签到、提交请假并查看出勤结果', icon: 'attendance', tone: 'blue', metric: '考勤记录' },
  { to: '/evaluation/', title: '我的评价', description: '查看教师反馈与维度加权结果', icon: 'evaluation', tone: 'violet', metric: '成长反馈' },
  { to: '/ai/', title: 'AI 学习助手', description: '围绕课程知识点获得启发式讲解', icon: 'ai', tone: 'cyan', metric: '智能辅导' },
  { to: '/password/', title: '账号安全', description: '定期更新密码，保护学习数据', icon: 'key', tone: 'blue', metric: '安全设置' },
])

onMounted(async () => {
  try {
    const [classData, courseData, assignmentData, practiceData, previewData] = await Promise.all([
      learningApi.classes(), learningApi.courses(), homeworkApi.assignments(), practiceApi.practices(), prestudyApi.tasks(),
    ])
    classes.value = classData.items; classCount.value = classData.count
    courses.value = courseData.items; courseCount.value = courseData.count
    assignments.value = assignmentData.items; practices.value = practiceData.items
    previewTasks.value = previewData.items
  } catch { errorMessage.value = '工作台数据加载失败，请刷新页面重试' }
  finally { loading.value = false }
})
</script>

<template>
  <AppShell title="工作台" subtitle="实时汇总你的教学与学习进度">
    <section class="welcome-card">
      <div><span class="welcome-tag">{{ auth.user ? roleName[auth.user.role] : '' }}空间</span><h2>你好，{{ auth.user?.display_name }}</h2><p>{{ isManager ? '今天也一起把课堂组织得清晰、高效。' : '今天也要稳稳完成每一项学习任务。' }}</p></div>
      <div class="welcome-orbit" aria-hidden="true"><span>叮</span><i /><i /><i /></div>
    </section>
    <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>
    <section class="stat-grid" aria-label="数据概览">
      <article class="stat-card"><div class="stat-icon blue"><AppIcon name="class" /></div><div><small>可访问班级</small><strong>{{ loading ? '—' : classCount }}</strong><span>个</span></div></article>
      <article class="stat-card"><div class="stat-icon cyan"><AppIcon name="course" /></div><div><small>课程总数</small><strong>{{ loading ? '—' : courseCount }}</strong><span>门</span></div></article>
      <article class="stat-card"><div class="stat-icon violet"><AppIcon name="homework" /></div><div><small>{{ isManager ? '进行中作业' : '待完成作业' }}</small><strong>{{ loading ? '—' : pendingAssignments }}</strong><span>项</span></div></article>
      <article class="stat-card"><div class="stat-icon green"><AppIcon name="practice" /></div><div><small>{{ isManager ? '进行中练习' : '可挑战练习' }}</small><strong>{{ loading ? '—' : pendingPractices }}</strong><span>项</span></div></article>
    </section>
    <section class="dashboard-section">
      <div class="section-heading"><div><p class="eyebrow">快捷入口</p><h2>{{ isManager ? '教学管理与课堂任务' : '我的学习空间' }}</h2></div><span>数据来自当前账号权限范围</span></div>
      <div class="module-grid"><RouterLink v-for="item in modules" :key="item.to" :to="item.to" class="module-card"><div class="module-icon" :class="item.tone"><AppIcon :name="item.icon" :size="21" /></div><div class="module-copy"><strong>{{ item.title }}</strong><p>{{ item.description }}</p><span>{{ item.metric }}</span></div><AppIcon class="module-arrow" name="arrow" :size="17" /></RouterLink></div>
    </section>
    <section class="content-grid">
      <article class="data-card"><header><div><small>班级概览</small><h3>{{ isManager ? '最近班级' : '我的班级' }}</h3></div><RouterLink v-if="isManager" to="/manage/classes/">查看全部</RouterLink></header><ul><li v-for="item in classes.slice(0, 4)" :key="item.id"><div class="row-badge">{{ item.name.slice(0, 1) }}</div><div><strong>{{ item.name }}</strong><small>{{ item.code }} · {{ item.academic_year }}</small></div><span>{{ item.student_count }} 人</span></li><li v-if="!classes.length && !loading" class="empty-row">暂无班级数据</li></ul></article>
      <article class="data-card"><header><div><small>课程概览</small><h3>{{ isManager ? '正在授课' : '我的课程' }}</h3></div><RouterLink v-if="isManager" to="/manage/courses/">查看全部</RouterLink></header><ul><li v-for="item in courses.slice(0, 4)" :key="item.id"><div class="row-badge course">{{ item.name.slice(0, 1) }}</div><div><strong>{{ item.name }}</strong><small>{{ item.code }} · {{ item.knowledge_point_count }} 个知识点</small></div><span>{{ item.class_count }} 个班</span></li><li v-if="!courses.length && !loading" class="empty-row">暂无课程数据</li></ul></article>
    </section>
  </AppShell>
</template>

<style scoped>
.welcome-card{position:relative;overflow:hidden;min-height:176px;display:flex;align-items:center;justify-content:space-between;padding:30px 34px;border-radius:20px;color:#fff;background:linear-gradient(125deg,#2f54eb 0%,#5269db 52%,#722ed1 100%);box-shadow:0 18px 42px rgba(47,84,235,.18)}.welcome-tag{display:inline-block;padding:5px 10px;border:1px solid rgba(255,255,255,.2);border-radius:999px;background:rgba(255,255,255,.1);font-size:11px}.welcome-card h2{margin:14px 0 7px;font-size:29px;letter-spacing:-.04em}.welcome-card p{margin:0;color:rgba(255,255,255,.74)}.welcome-orbit{position:relative;display:grid;place-items:center;width:112px;height:112px;margin-right:24px;border:1px solid rgba(255,255,255,.2);border-radius:50%}.welcome-orbit span{display:grid;place-items:center;width:62px;height:62px;border-radius:21px;background:rgba(255,255,255,.16);font-size:23px;font-weight:900;backdrop-filter:blur(10px)}.welcome-orbit i{position:absolute;width:9px;height:9px;border-radius:50%;background:#fff}.welcome-orbit i:nth-child(2){top:4px}.welcome-orbit i:nth-child(3){right:1px;bottom:24px}.welcome-orbit i:nth-child(4){left:4px;bottom:16px}.stat-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:15px;margin:20px 0 28px}.stat-card{display:flex;align-items:center;gap:14px;min-height:100px;padding:18px;border:1px solid #e8ecf4;border-radius:15px;background:#fff;box-shadow:0 5px 18px rgba(30,41,82,.045)}.stat-icon{display:grid;place-items:center;width:43px;height:43px;border-radius:13px}.stat-icon.blue,.module-icon.blue{color:#2f54eb;background:#edf1ff}.stat-icon.cyan,.module-icon.cyan{color:#0891a4;background:#e8f9fb}.stat-icon.violet,.module-icon.violet{color:#7c4bd9;background:#f2ecff}.stat-icon.green,.module-icon.green{color:#188b72;background:#e8f8f3}.module-icon.amber{color:#bd7723;background:#fff5df}.stat-card>div:last-child{display:flex;align-items:baseline;gap:4px;flex-wrap:wrap}.stat-card small{width:100%;color:#8a96aa;font-size:11px}.stat-card strong{color:#1c2940;font-size:27px;font-variant-numeric:tabular-nums}.stat-card span{color:#9ba5b6;font-size:11px}.dashboard-section{margin-bottom:26px}.section-heading{display:flex;align-items:end;justify-content:space-between;margin-bottom:13px}.section-heading h2{margin:4px 0 0;font-size:18px}.section-heading>span{color:#98a2b3;font-size:11px}.module-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.module-card{display:flex;align-items:center;gap:13px;min-height:118px;padding:18px;border:1px solid #e7ebf3;border-radius:15px;color:inherit;background:#fff;text-decoration:none;box-shadow:0 5px 18px rgba(30,41,82,.035);transition:transform .18s,box-shadow .18s,border-color .18s}.module-card:hover{transform:translateY(-3px);border-color:#cad5f3;box-shadow:0 13px 30px rgba(30,41,82,.09)}.module-icon{display:grid;place-items:center;width:44px;height:44px;border-radius:13px;flex:0 0 auto}.module-copy{min-width:0}.module-copy strong{font-size:14px}.module-copy p{margin:5px 0;color:#8591a4;font-size:11px;line-height:1.5}.module-copy span{color:#51617a;font-size:11px;font-weight:700}.module-arrow{margin-left:auto;color:#a6afbd}.content-grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}.data-card{overflow:hidden;border:1px solid #e7ebf3;border-radius:16px;background:#fff;box-shadow:0 5px 18px rgba(30,41,82,.035)}.data-card header{display:flex;align-items:center;justify-content:space-between;padding:18px 20px 12px}.data-card header small{color:#98a2b3}.data-card h3{margin:3px 0 0;font-size:16px}.data-card header a{color:#2f54eb;font-size:11px;text-decoration:none}.data-card ul{list-style:none;margin:0;padding:0 20px 12px}.data-card li{display:flex;align-items:center;gap:11px;padding:12px 0;border-top:1px solid #eff2f6}.row-badge{display:grid;place-items:center;width:36px;height:36px;border-radius:10px;color:#5269db;background:#edf1ff;font-weight:800}.row-badge.course{color:#138f82;background:#e8f8f3}.data-card li>div:nth-child(2){min-width:0;flex:1;display:grid;gap:3px}.data-card li strong,.data-card li small{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.data-card li strong{font-size:12px}.data-card li small,.data-card li>span{color:#8d98a8;font-size:10px}.empty-row{justify-content:center!important;color:#98a2b3;font-size:12px}@media(max-width:1080px){.stat-grid{grid-template-columns:repeat(2,1fr)}.module-grid{grid-template-columns:repeat(2,1fr)}}@media(max-width:680px){.welcome-card{padding:24px}.welcome-orbit{display:none}.stat-grid,.module-grid,.content-grid{grid-template-columns:1fr}.section-heading>span{display:none}}
</style>
