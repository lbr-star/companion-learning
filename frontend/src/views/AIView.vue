<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import AppShell from '../components/AppShell.vue'
import { aiApi, type AIInteraction, type AIStatus } from '../api/ai'
import { ApiError } from '../api/client'
import { learningApi, type Course, type KnowledgePoint } from '../api/learning'
import { studentLocale } from '../i18n/studentLocale'

const status = ref<AIStatus | null>(null)
const courses = ref<Course[]>([])
const points = ref<KnowledgePoint[]>([])
const history = ref<AIInteraction[]>([])
const courseId = ref(0)
const pointId = ref(0)
const question = ref('')
const loading = ref(true)
const asking = ref(false)
const errorMessage = ref('')
const conversation = ref<HTMLElement | null>(null)
const selectedCourse = computed(() => courses.value.find((item) => item.id === courseId.value))
const providerName = computed(() => status.value?.provider === 'zhipu' ? '智谱 AI' : '硅基流动')

function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return 'AI 服务请求失败，请稍后重试'
  if (error.code === 'ai_not_configured') return 'AI 服务尚未配置，请管理员设置硅基流动 API Key 和模型。'
  if (error.code === 'ai_insufficient_balance') return `${providerName.value}账户余额不足，或当前模型需要付费额度。`
  if (error.code === 'ai_model_not_found') return '当前配置的模型不存在，请检查完整模型 ID。'
  if (error.code === 'ai_authentication_failed') return `${providerName.value} API Key 无效、已过期或无权调用当前模型。`
  if (error.code === 'ai_provider_rate_limited') return `${providerName.value}调用频率已达上限，请稍后再试。`
  if (error.code === 'rate_limited') return '提问过于频繁，请稍后再试。'
  return error.message
}

async function loadPoints() {
  pointId.value = 0
  points.value = courseId.value ? (await learningApi.knowledgePoints(courseId.value)).items : []
}

async function initialize() {
  loading.value = true
  try {
    const [statusData, courseData, historyData] = await Promise.all([
      aiApi.status(), learningApi.courses(), aiApi.history(),
    ])
    status.value = statusData
    courses.value = courseData.items
    history.value = historyData.items.reverse()
    courseId.value = courses.value[0]?.id ?? 0
    await loadPoints()
  } catch (error) { errorMessage.value = errorText(error) }
  finally { loading.value = false }
}

async function ask() {
  const text = question.value.trim()
  if (!text || asking.value) return
  asking.value = true; errorMessage.value = ''
  try {
    const result = await aiApi.ask(courseId.value || null, pointId.value || null, text)
    history.value.push(result)
    question.value = ''
    await nextTick()
    conversation.value?.scrollTo({ top: conversation.value.scrollHeight, behavior: 'smooth' })
  } catch (error) { errorMessage.value = errorText(error) }
  finally { asking.value = false }
}

function dateText(value: string) {
  return new Date(value).toLocaleString(studentLocale.value, { hour12: false })
}

onMounted(initialize)
</script>

<template>
  <AppShell title="AI 学习助手" subtitle="既能结合课程答疑，也能陪你轻松交流">
    <section class="assistant-hero">
      <div><p class="eyebrow">{{ providerName }} · LEARNING COMPANION</p><h2>学习答疑，也可以简单聊聊</h2><p>课程问题会优先结合知识点回答；问候、学习建议和日常交流也能自然回应。</p></div>
      <span class="provider-state" :class="{ ready: status?.configured }"><i />{{ status?.configured ? `已连接 · ${status.model}` : '等待配置模型' }}</span>
    </section>
    <p v-if="!loading && !status?.configured" class="notice">AI 功能代码已经就绪，但服务端尚未配置 {{ providerName }} 密钥和模型 ID。</p>
    <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>

    <section class="assistant-layout">
      <aside class="card context-panel">
        <p class="eyebrow">提问范围</p><h3>课程上下文</h3>
        <label>课程</label><select v-model.number="courseId" @change="loadPoints"><option :value="0">不指定课程（自由对话）</option><option v-for="item in courses" :key="item.id" :value="item.id">{{ item.name }}</option></select>
        <label>指定知识点</label><select v-model.number="pointId" :disabled="!courseId"><option :value="0">全部已发布知识点</option><option v-for="item in points" :key="item.id" :value="item.id">{{ item.title }}</option></select>
        <div class="context-summary"><strong>{{ selectedCourse?.name || '自由对话' }}</strong><span>{{ selectedCourse ? `${points.length} 个可用知识点` : '无需选择课程即可发送' }}</span></div>
        <p class="privacy-note">姓名、邮箱、手机号和长证件编号不应写入问题；系统还会进行基础脱敏。</p>
      </aside>

      <section class="card chat-panel">
        <div ref="conversation" class="conversation">
          <div v-if="loading" class="empty-chat">正在加载 AI 助手…</div>
          <div v-else-if="!history.length" class="empty-chat"><span>叮</span><h3>有什么想聊的？</h3><p>可以问课程问题，也可以说“你好”或聊聊今天的学习计划。</p></div>
          <article v-for="item in history" :key="item.id" class="exchange">
            <div class="question"><small>你 · {{ item.course_name || '自由对话' }} · {{ dateText(item.created_at) }}</small><p>{{ item.question }}</p></div>
            <div class="answer"><div class="assistant-avatar">叮</div><div><small>AI 学习助手 · {{ item.model_name }}</small><p>{{ item.answer || (item.status === 'failed' ? '本次请求失败，请稍后重试。' : '正在生成回答…') }}</p><div v-if="item.citations.length" class="citations"><span>依据</span><em v-for="source in item.citations" :key="source.knowledge_point_id">{{ source.code }} · {{ source.title }}</em></div></div></div>
          </article>
          <div v-if="asking" class="thinking"><i /><i /><i /><span>正在认真思考…</span></div>
        </div>
        <form class="composer" @submit.prevent="ask"><textarea v-model="question" maxlength="1000" placeholder="输入课程问题，或简单聊聊…" :disabled="asking || !status?.configured" @keydown.ctrl.enter.prevent="ask" /><div><small>Ctrl + Enter 发送 · 最多 1000 字</small><button type="button" class="button primary" :disabled="asking || !status?.configured || !question.trim()" @click="ask">{{ asking ? '生成中…' : '发送消息' }}</button></div></form>
      </section>
    </section>
  </AppShell>
</template>

<style scoped>
.assistant-hero{display:flex;align-items:center;justify-content:space-between;gap:24px;margin-bottom:20px;padding:25px 28px;border-radius:18px;color:#fff;background:linear-gradient(120deg,#172554,#2f54eb 62%,#6d5bd0);box-shadow:0 16px 38px rgba(42,69,159,.18)}.assistant-hero h2{margin:5px 0 7px}.assistant-hero p{margin:0;color:rgba(255,255,255,.7)}.assistant-hero .eyebrow{color:#b9c7ff}.provider-state{display:flex;align-items:center;gap:8px;max-width:320px;padding:9px 12px;border:1px solid rgba(255,255,255,.16);border-radius:999px;background:rgba(255,255,255,.08);font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.provider-state i{width:8px;height:8px;border-radius:50%;background:#f2a65a}.provider-state.ready i{background:#55d6be;box-shadow:0 0 0 4px rgba(85,214,190,.14)}.assistant-layout{display:grid;grid-template-columns:270px minmax(0,1fr);gap:18px}.context-panel{align-self:start;padding:21px;display:grid;gap:9px}.context-panel h3{margin:0 0 8px}.context-panel label{margin-top:8px;font-size:12px;font-weight:800}.context-panel select{width:100%;padding:10px;border:1px solid #dce3ee;border-radius:9px;background:#fff}.context-summary{display:grid;gap:4px;margin-top:12px;padding:13px;border-radius:11px;background:#f1f4fc}.context-summary span,.privacy-note{color:#7c899c;font-size:11px}.privacy-note{line-height:1.6}.chat-panel{min-height:620px;overflow:hidden;display:grid;grid-template-rows:1fr auto}.conversation{max-height:620px;overflow:auto;padding:24px}.empty-chat{min-height:360px;display:grid;place-content:center;justify-items:center;text-align:center;color:#7e8aa0}.empty-chat>span{display:grid;place-items:center;width:56px;height:56px;border-radius:18px;color:#fff;background:linear-gradient(145deg,#5269db,#765bd2);font-size:21px;font-weight:900}.empty-chat h3{margin:15px 0 5px;color:#26334c}.empty-chat p{margin:0}.exchange{display:grid;gap:14px;margin-bottom:25px}.question{justify-self:end;max-width:78%;padding:12px 15px;border-radius:14px 14px 4px 14px;background:#edf1ff}.question small,.answer small{color:#7f8ba0;font-size:10px}.question p,.answer p{margin:6px 0 0;line-height:1.75;white-space:pre-wrap}.answer{display:flex;gap:11px;max-width:88%}.assistant-avatar{display:grid;place-items:center;flex:0 0 auto;width:34px;height:34px;border-radius:11px;color:#fff;background:#223b83;font-weight:900}.citations{display:flex;gap:7px;flex-wrap:wrap;margin-top:11px}.citations span,.citations em{padding:4px 8px;border-radius:999px;font-size:10px;font-style:normal}.citations span{color:#5269db;background:#edf1ff}.citations em{color:#546277;background:#f2f4f7}.thinking{display:flex;align-items:center;gap:5px;color:#78869a;font-size:11px}.thinking i{width:7px;height:7px;border-radius:50%;background:#5269db;animation:pulse 1s infinite alternate}.thinking i:nth-child(2){animation-delay:.2s}.thinking i:nth-child(3){animation-delay:.4s}.thinking span{margin-left:5px}.composer{padding:15px;border-top:1px solid #e9edf4;background:#fbfcfe}.composer textarea{width:100%;min-height:88px;padding:12px;border:1px solid #d8e0ec;border-radius:11px;resize:vertical}.composer>div{display:flex;align-items:center;justify-content:space-between;margin-top:9px}.composer small{color:#8b97a9}@keyframes pulse{to{opacity:.25;transform:translateY(-2px)}}@media(max-width:850px){.assistant-layout{grid-template-columns:1fr}.context-panel{grid-template-columns:1fr 1fr}.context-panel h3,.context-panel .eyebrow,.context-summary,.privacy-note{grid-column:1/-1}.chat-panel{min-height:520px}}@media(max-width:620px){.assistant-hero{align-items:flex-start;flex-direction:column}.provider-state{max-width:100%}.context-panel{grid-template-columns:1fr}.context-panel>*{grid-column:auto!important}.conversation{padding:16px}.question,.answer{max-width:100%}.composer>div{align-items:flex-start;gap:10px}.composer small{max-width:160px}}
</style>
