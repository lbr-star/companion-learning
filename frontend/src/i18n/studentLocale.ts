import { computed, ref, watch, type Ref } from 'vue'

export type StudentLocale = 'zh-CN' | 'en-US'

const STORAGE_KEY = 'companion-student-locale'
const storedLocale = window.localStorage.getItem(STORAGE_KEY)
export const studentLocale = ref<StudentLocale>(storedLocale === 'en-US' ? 'en-US' : 'zh-CN')

watch(studentLocale, (value) => {
  window.localStorage.setItem(STORAGE_KEY, value)
  document.documentElement.lang = value
}, { immediate: true })

export function toggleStudentLocale() {
  studentLocale.value = studentLocale.value === 'zh-CN' ? 'en-US' : 'zh-CN'
}

export function useStudentLocale() {
  return {
    locale: studentLocale,
    isEnglish: computed(() => studentLocale.value === 'en-US'),
    toggleLocale: toggleStudentLocale,
  }
}

const translations: Record<string, string> = {
  '伴学小叮当': 'Learning Companion',
  'AI 课堂助手': 'AI Classroom Assistant',
  'AI 课堂助手 · 学生端': 'AI Classroom Assistant · Student',
  '学生端': 'Student',
  '学生': 'Student',
  '学生空间': 'Student Space',
  '学习空间': 'Learning Space',
  '当前空间': 'Current Space',
  '在线学习中心': 'Online Learning Center',
  '学习首页': 'Learning Home',
  '我的学情': 'My Progress',
  '我的奖章': 'My Badges',
  '每天都有新的开始，每一次努力都会被记录': 'Every day is a fresh start, and every effort is recorded',
  'MY HONOR WALL': 'MY HONOR WALL',
  '累计获得': 'Total earned',
  '枚奖章，积累': 'badges, with',
  '分荣誉积分。': 'honor points.',
  '今日已获得': 'Earned today',
  '今日待解锁': 'Available today',
  '获得记录': 'Award History',
  '保留日期、课程和获得原因': 'Dates, courses, and reasons are retained',
  '完成学习任务后，第一枚奖章会出现在这里。': 'Your first badge will appear here after you complete a learning task.',
  '出勤小达人': 'Attendance Achiever',
  '预习小先锋': 'Preview Pioneer',
  '勤学好问': 'Inquisitive Learner',
  '代码小能手': 'Coding Helper',
  '预处理工程师': 'Preprocessing Engineer',
  '特征工程专家': 'Feature Engineering Expert',
  '算法小达人': 'Algorithm Achiever',
  '伴学之星': 'Learning Companion Star',
  '按时完成课堂签到': 'Checked in on time',
  '完整完成一次课前预习': 'Completed a full pre-class preview',
  '提出一个符合规则的有效学习问题': 'Asked a valid learning question',
  '课堂编程练习正确或修改后正确': 'Completed a coding exercise correctly',
  '通过第一关': 'Cleared Level 1',
  '通过第二关': 'Cleared Level 2',
  '通过第三关': 'Cleared Level 3',
  '集齐七枚基础奖章': 'Collected all seven core badges',
  '铜章': 'Bronze Tier',
  '银章': 'Silver Tier',
  '金章': 'Gold Tier',
  '待启程': 'Getting Started',
  '综合成长': 'Overall Growth',
  '我的预习': 'My Preview',
  '练习闯关': 'Practice Challenges',
  '闯关游戏': 'Challenges',
  '退出登录': 'Sign out',
  '打开导航': 'Open navigation',
  '关闭导航': 'Close navigation',
  '应用导航': 'Application navigation',
  '实时数据': 'Live Data',
  '工作台': 'Dashboard',
  '实时汇总你的教学与学习进度': 'A live overview of your learning progress',
  '今天也要稳稳完成每一项学习任务。': 'Keep making steady progress on every learning task today.',
  '可访问班级': 'Accessible Classes',
  '课程总数': 'Total Courses',
  '待完成作业': 'Pending Homework',
  '可挑战练习': 'Available Practice',
  '快捷入口': 'Quick Access',
  '我的学习空间': 'My Learning Space',
  '数据来自当前账号权限范围': 'Data is limited to the current account permissions',
  '成长数据': 'Growth Data',
  '成长反馈': 'Growth Feedback',
  '智能辅导': 'Smart Tutoring',
  '实时学习画像': 'Live Learning Profile',
  '安全设置': 'Security Settings',
  '查看完成率、掌握度与个性化建议': 'View completion, mastery, and personalized suggestions',
  '完成课前学习并同步笔记和疑问': 'Complete previews and sync notes and questions',
  '查看要求、提交答案和教师反馈': 'View requirements, submit answers, and read teacher feedback',
  '完成课堂练习并即时查看判分解析': 'Complete practice and view instant grading explanations',
  '按时签到、提交请假并查看出勤结果': 'Check in, request leave, and view attendance results',
  '查看教师反馈与维度加权结果': 'View teacher feedback and weighted dimension results',
  '围绕课程知识点获得启发式讲解': 'Get guided explanations based on course knowledge points',
  '定期更新密码，保护学习数据': 'Update your password regularly to protect learning data',
  '班级概览': 'Class Overview',
  '我的班级': 'My Classes',
  '课程概览': 'Course Overview',
  '我的课程': 'My Courses',
  '暂无班级数据': 'No class data',
  '暂无课程数据': 'No course data',
  '工作台数据加载失败，请刷新页面重试': 'Dashboard data could not be loaded. Please refresh and try again.',
  '学情分析': 'Learning Analytics',
  '从数据看见每一位学生': 'See learning progress through data',
  '看见自己的每一步成长': 'See every step of your growth',
  '正在准备数据': 'Preparing data',
  '学情数据加载失败，请稍后重试': 'Learning analytics could not be loaded. Please try again later.',
  '筛选数据加载失败': 'Filter data could not be loaded.',
  '综合分': 'Composite Score',
  '进步情况': 'Progress Change',
  '累计完成率': 'Overall Completion',
  '课堂出勤率': 'Attendance Rate',
  '作业完成率': 'Homework Completion',
  '练习通过率': 'Practice Pass Rate',
  '本周期内学习表现的变化趋势': 'Learning performance trend during this cycle',
  '暂无足够数据，产生两次以上记录后趋势会更直观。': 'Not enough data yet. The trend will be clearer after at least two records.',
  '知识掌握': 'Knowledge Mastery',
  '作业与练习反映出的知识理解程度': 'Knowledge understanding reflected in homework and practice',
  '任务完成': 'Task Completion',
  '预习、作业和练习的完成情况': 'Completion of previews, homework, and practice',
  '课堂参与': 'Class Participation',
  '课堂出勤、练习参与和学习互动情况': 'Attendance, practice participation, and learning interactions',
  '学习态度': 'Learning Attitude',
  '学习投入、出勤和主动完成情况': 'Engagement, attendance, and proactive completion',
  '所有指标由当前账号权限范围内的业务记录实时计算。': 'All metrics are calculated in real time from learning records available to this account.',
  '学情筛选': 'Analytics Filters',
  '全部课程': 'All Courses',
  '刷新数据': 'Refresh Data',
  '核心学情指标': 'Core Learning Metrics',
  '最新综合评价': 'Latest Composite Evaluation',
  '预习完成': 'Preview Completion',
  '闯关成长': 'Challenge Growth',
  '综合评价分数趋势': 'Composite Evaluation Trend',
  '预习投入与完成趋势': 'Preview Engagement and Completion Trend',
  '闯关成绩与奖励趋势': 'Challenge Results and Rewards Trend',
  '学生互评趋势': 'Peer Review Trend',
  '匿名汇总': 'Anonymous Summary',
  '尚无已发布评价结果。': 'No published evaluation results yet.',
  '尚无预习记录。': 'No preview records yet.',
  '尚无闯关记录。': 'No challenge records yet.',
  '尚无已发布的学生互评结果。': 'No published peer review results yet.',
  '作业完成': 'Homework Completion',
  '发布任务': 'Published Tasks',
  '应交记录': 'Expected Submissions',
  '平均得分': 'Average Score',
  '练习掌握': 'Practice Mastery',
  '参与人次': 'Participations',
  '累计作答': 'Total Attempts',
  '课程对比': 'Course Comparison',
  '各课程学习表现': 'Learning Performance by Course',
  '考勤': 'Attendance',
  '评价': 'Evaluation',
  '当前范围暂无课程数据': 'No course data in the current scope',
  '下一步': 'Next Steps',
  '个性化学习建议': 'Personalized Learning Suggestions',
  '暂无足够学习数据，完成课程任务后将生成个性化建议。': 'Not enough learning data yet. Personalized suggestions will appear after you complete course tasks.',
  '学习动态': 'Learning Activity',
  '最近发生的学习行为': 'Recent Learning Activity',
  '暂无学习动态，完成任务后数据会显示在这里。': 'No learning activity yet. Data will appear here after you complete tasks.',
  '预习管理': 'Preview Management',
  '课前学情准备': 'Pre-class Preparation',
  '按要求完成预习，学习数据会同步给老师。': 'Complete the preview as required. Your learning data will be shared with your teacher.',
  '完成课前学习、记录笔记和疑问': 'Complete pre-class learning and record notes and questions',
  '预习任务': 'Preview Task',
  '课程 / 班级': 'Course / Class',
  '截止与建议时长': 'Due Date / Suggested Time',
  '我的进度': 'My Progress',
  '操作': 'Actions',
  '开始预习': 'Start Preview',
  '继续预习': 'Continue Preview',
  '未开始': 'Not Started',
  '进行中': 'In Progress',
  '已完成': 'Completed',
  '已关闭': 'Closed',
  '待补充三级知识点': 'Knowledge Point Needed',
  '预习内容与要求': 'Preview Instructions',
  '打开老师提供的学习资料 →': 'Open the learning resource →',
  '我的预习反馈': 'My Preview Feedback',
  '保存后老师即可看到最新数据': 'Your teacher can see the latest data after you save',
  '完成进度': 'Completion Progress',
  '预习笔记': 'Preview Notes',
  '记录学到的概念、方法或自己的理解': 'Record concepts, methods, or your own understanding',
  '还存在什么疑问？': 'What questions do you still have?',
  '老师会在课前看到，可以留空': 'Your teacher will see this before class. You may leave it blank.',
  '难度感受': 'Perceived Difficulty',
  '暂不评价': 'Not Rated',
  '很容易': 'Very Easy',
  '较容易': 'Easy',
  '适中': 'Moderate',
  '较难': 'Difficult',
  '很难': 'Very Difficult',
  '累计用时': 'Total Time',
  '学习时长': 'Learning Time',
  '任务进度': 'Task Progress',
  '保存进度': 'Save Progress',
  '标记为已完成': 'Mark Completed',
  '该预习已关闭或超过截止时间，当前数据仅可查看。': 'This preview is closed or overdue. The current data is read-only.',
  '暂无可访问的预习任务。': 'No accessible preview tasks.',
  '预习已完成，老师已收到数据': 'Preview completed. Your teacher has received the data.',
  '预习进度已保存，老师可以查看': 'Preview progress saved. Your teacher can view it.',
  '我的作业': 'My Homework',
  '查看作业要求、提交答案并查看批改结果。': 'View requirements, submit answers, and read grading results.',
  '查看作业要求、提交答案并查看批改结果': 'View requirements, submit answers, and read grading results',
  '待办与记录': 'Tasks and Records',
  '作业': 'Homework',
  '截止时间': 'Due Date',
  '我的状态': 'My Status',
  '去完成': 'Open',
  '提交作业': 'Submit Homework',
  '更新提交': 'Update Submission',
  '尚未提交': 'Not Submitted',
  '已提交': 'Submitted',
  '已批改': 'Graded',
  '未提交': 'Not Submitted',
  '不可提交': 'Submission Unavailable',
  '作业内容': 'Homework Content',
  '输入作业答案': 'Enter your homework answer',
  '保存中…': 'Saving…',
  '提交中…': 'Submitting…',
  '作业已提交，可以在截止前继续修改': 'Homework submitted. You can update it before the deadline.',
  '老师暂未填写反馈': 'No teacher feedback yet',
  '教学任务闭环': 'Learning Task Workflow',
  '教师未填写评语': 'No teacher comment yet',
  '我的答案': 'My Answer',
  '填写答案；也可以只上传附件。': 'Enter an answer, upload an attachment, or both.',
  '附件（PDF、Word、TXT、PNG、JPG，最大 10 MB）': 'Attachment (PDF, Word, TXT, PNG, JPG; max 10 MB)',
  '正在加载作业…': 'Loading homework…',
  '未关联知识点': 'No Knowledge Point',
  '修改提交': 'Edit Submission',
  '暂无可访问的作业。': 'No accessible homework.',
  '我的练习': 'My Practice',
  '完成正式练习、查看答案解析与错题辅导。': 'Complete formal practice and view explanations and tutoring.',
  '完成正式练习、查看答案解析与错题辅导': 'Complete formal practice and view explanations and tutoring',
  '正式练习与闯关游戏已分开，练习成绩单独统计。': 'Formal practice and challenges are separate. Practice scores are tracked independently.',
  '练习': 'Practice',
  '知识点': 'Knowledge Point',
  '要求': 'Requirements',
  '结果': 'Result',
  '开始练习': 'Start Practice',
  '查看结果': 'View Result',
  '再次练习': 'Try Again',
  '不可作答': 'Unavailable',
  '单选题': 'Single Choice',
  '多选题': 'Multiple Choice',
  '判断题': 'True / False',
  '填空题': 'Fill in the Blank',
  '简答题': 'Short Answer',
  '编程题': 'Programming',
  'Python 编程题': 'Python Programming',
  '正确': 'True',
  '错误': 'False',
  '请输入答案': 'Enter your answer',
  '请输入 Python 代码': 'Enter Python code',
  '提交答案': 'Submit Answers',
  '判分中…': 'Grading…',
  '练习已通过！': 'Practice passed!',
  '本次未通过': 'Not passed this time',
  '你的答案': 'Your Answer',
  '参考答案': 'Reference Answer',
  '通过': 'Passed',
  '未通过': 'Not Passed',
  '未完全通过': 'Not Fully Passed',
  '暂无解析': 'No explanation available',
  '本次练习未通过，正在生成 AI 错题辅导': 'This attempt was not passed. AI tutoring is being generated.',
  '回答生成中…': 'Generating response…',
  '本次回答生成失败，请稍后重新提问。': 'The response could not be generated. Please ask again later.',
  '发送追问': 'Send Follow-up',
  '确定性自动判分': 'Deterministic Automatic Grading',
  '规则': 'Rules',
  '练习任务': 'Practice Task',
  '及格分数': 'Pass Score',
  '尝试次数': 'Attempts',
  '作答次数': 'Attempts',
  '挑战次数': 'Attempts',
  '不限次数': 'Unlimited attempts',
  '作答次数不限': 'Unlimited attempts',
  '历次作答': 'Attempt History',
  '正在加载练习…': 'Loading practice…',
  '暂无可访问的练习。': 'No accessible practice.',
  '还有题目未作答，提交前请检查。': 'Some questions are unanswered. Please check before submitting.',
  '错因分析': 'Error Analysis',
  '推荐复习知识点': 'Recommended Knowledge Points',
  '针对性练习': 'Targeted Practice',
  '检查答案': 'Check Answer',
  '回答正确': 'Correct',
  '复习建议': 'Review Suggestions',
  '小叮当错题辅导': 'Companion Mistake Tutoring',
  '继续问小叮当': 'Continue with Companion',
  '我的追问': 'My Follow-up',
  '最多 800 字；追问只用于辅导，不会修改练习成绩。': 'Up to 800 characters. Follow-ups are for tutoring only and never change practice scores.',
  '闯关游戏管理': 'Challenge Management',
  '闯关主题': 'Challenge Topics',
  '按顺序解锁关卡，赢取星星、积分与奖章': 'Unlock levels in order and earn stars, points, and badges',
  '知识闯关地图': 'Knowledge Challenge Map',
  '返回主题': 'Back to Challenges',
  '已通关': 'Cleared',
  '挑战成绩': 'Challenge Results',
  '累计星星': 'Total Stars',
  '累计积分': 'Total Points',
  '星星': 'Stars',
  '积分': 'Points',
  '第': 'Level',
  '关': '',
  '未解锁': 'Locked',
  '次数已用完': 'No Attempts Left',
  '开始挑战': 'Start Challenge',
  '重新挑战': 'Try Again',
  '提交挑战': 'Submit Challenge',
  '尚未通关': 'Not Cleared',
  '通关成功': 'Challenge Cleared',
  '本次未通关，可查看解析后再次挑战': 'Not cleared this time. Review the explanations and try again.',
  '返回地图': 'Back to Map',
  '练习成绩与闯关奖励相互独立，闯关失败不会影响正式练习。': 'Practice scores and challenge rewards are independent. A failed challenge does not affect formal practice.',
  '本次获得积分。每道题的判分与解析如下：': 'Points earned. Grading and explanations are shown below.',
  '暂无情境说明': 'No scenario description',
  '进入地图': 'Open Map',
  '正在加载闯关活动…': 'Loading challenges…',
  '暂无可访问的闯关活动。': 'No accessible challenges.',
  '关卡与奖励': 'Levels and Rewards',
  '我的考勤': 'My Attendance',
  '查看当前签到窗口、个人记录和请假审核结果。': 'View open check-ins, personal records, and leave request results.',
  '考勤场次': 'Attendance Sessions',
  '状态': 'Status',
  '时间': 'Time',
  '我的记录': 'My Record',
  '立即签到': 'Check In Now',
  '签到中': 'Checking In',
  '签到成功': 'Checked In',
  '出勤': 'Present',
  '迟到': 'Late',
  '缺勤': 'Absent',
  '请假': 'On Leave',
  '申请请假': 'Request Leave',
  '重新请假': 'Request Again',
  '请假理由': 'Reason for Leave',
  '提交申请': 'Submit Request',
  '待审核': 'Pending Review',
  '已批准': 'Approved',
  '已驳回': 'Rejected',
  '请假申请已提交，等待教师审核': 'Leave request submitted and awaiting teacher review.',
  '按时签到、申请请假并查看考勤结果': 'Check in on time, request leave, and view attendance results',
  '课堂到课闭环': 'Class Attendance Workflow',
  '从开放签到到缺勤结算，每一条记录都保留来源。': 'Every record retains its source, from check-in opening through absence settlement.',
  '开始时间': 'Start Time',
  '结束时间': 'End Time',
  '尚未签到': 'Not Checked In',
  '尚未记录': 'No Record',
  '正常出勤': 'Present',
  '考勤记录': 'Attendance Record',
  '全部状态': 'All Statuses',
  '当前没有需要处理的考勤。': 'There are no attendance sessions to handle right now.',
  '正在加载考勤数据…': 'Loading attendance data…',
  '暂无考勤记录': 'No attendance records',
  '我的评价': 'My Evaluation',
  '完成匿名互评，查看老师发布的个人成长建议。': 'Complete anonymous peer reviews and view published growth feedback.',
  '我的成长评价': 'My Growth Evaluation',
  '三维成长评价': 'Three-dimensional Growth Evaluation',
  '暂无评价周期': 'No evaluation cycles yet',
  '老师尚未开放评价任务。': 'Your teacher has not opened an evaluation task yet.',
  '综合评价': 'Composite Evaluation',
  '教师评价': 'Teacher Evaluation',
  '匿名互评': 'Anonymous Peer Review',
  '小叮当评价': 'Companion Evaluation',
  '教师综合评语': 'Teacher Summary',
  '小叮当综合建议': 'Companion Suggestions',
  '学生互评': 'Peer Review',
  '互评得分': 'Peer Score',
  '提交互评': 'Submit Peer Review',
  '互评已提交，感谢你的认真反馈': 'Peer review submitted. Thank you for your thoughtful feedback.',
  '复核申请': 'Review Request',
  '请先填写复核理由': 'Please enter a reason for the review request.',
  '提交复核': 'Submit Review Request',
  '复核申请已提交，老师处理后会保留处理记录。': 'Review request submitted. The handling record will be retained.',
  '学生评价': 'Student Evaluation',
  '学生互评、教师评价与小叮当学习数据评价': 'Peer, teacher, and Companion learning-data evaluation',
  '评价周期': 'Evaluation Cycle',
  '请选择评价周期': 'Select an evaluation cycle',
  '评价结果尚未发布': 'Evaluation results have not been published',
  '我的结果': 'My Results',
  '收到互评': 'Peer Reviews Received',
  '参与情况': 'Participation',
  '老师正在汇总教师评价、匿名互评和小叮当学习数据评价。': 'Your teacher is compiling teacher, peer, and Companion evaluations.',
  '三来源分数': 'Three-source Scores',
  '评价维度': 'Evaluation Dimensions',
  '评价趋势仅使用已向学生发布的结果': 'Trends include only results published to students',
  '对结果有疑问？可提交一次复核申请': 'Questions about the result? You may submit one review request.',
  '复核理由': 'Reason for Review',
  '暂无文字评价': 'No written evaluation',
  '暂无建议': 'No suggestions',
  'AI 学习助手': 'AI Learning Assistant',
  '既能结合课程答疑，也能陪你轻松交流': 'Course-aware answers and friendly learning conversations',
  '学习答疑，也可以简单聊聊': 'Ask about learning or simply have a chat',
  '课程问题会优先结合知识点回答；问候、学习建议和日常交流也能自然回应。': 'Course questions use knowledge points first, while greetings and learning advice remain natural.',
  '等待配置模型': 'Waiting for model configuration',
  '提问范围': 'Question Scope',
  '课程上下文': 'Course Context',
  '课程': 'Course',
  '不指定课程（自由对话）': 'No course (free conversation)',
  '指定知识点': 'Specific Knowledge Point',
  '全部已发布知识点': 'All published knowledge points',
  '自由对话': 'Free Conversation',
  '无需选择课程即可发送': 'Send a message without selecting a course',
  '姓名、邮箱、手机号和长证件编号不应写入问题；系统还会进行基础脱敏。': 'Do not include names, emails, phone numbers, or long ID numbers. Basic redaction is also applied.',
  '正在加载 AI 助手…': 'Loading AI assistant…',
  '有什么想聊的？': 'What would you like to discuss?',
  '可以问课程问题，也可以说“你好”或聊聊今天的学习计划。': 'Ask a course question, say hello, or discuss today’s study plan.',
  '你': 'You',
  '依据': 'Sources',
  '正在认真思考…': 'Thinking carefully…',
  '输入课程问题，或简单聊聊…': 'Enter a course question or start a conversation…',
  '发送消息': 'Send',
  '生成中…': 'Generating…',
  '本次请求失败，请稍后重试。': 'This request failed. Please try again later.',
  '正在生成回答…': 'Generating an answer…',
  'AI 服务请求失败，请稍后重试': 'AI request failed. Please try again later.',
  'AI 服务尚未配置，请管理员设置硅基流动 API Key 和模型。': 'AI is not configured. Please ask an administrator to configure the API key and model.',
  '当前配置的模型不存在，请检查完整模型 ID。': 'The configured model was not found. Please check the complete model ID.',
  '提问过于频繁，请稍后再试。': 'Too many questions. Please try again later.',
  '智谱 AI': 'Zhipu AI',
  '硅基流动': 'SiliconFlow',
  '切换为英文': 'Switch to English',
  '切换为中文': 'Switch to Chinese',
  '账号安全': 'Account Security',
  '更新登录密码并保护账号数据': 'Update your password and protect your account data',
  '修改密码': 'Change Password',
  '当前密码': 'Current Password',
  '新密码': 'New Password',
  '确认新密码': 'Confirm New Password',
  '学生密码不限制长度或复杂度，但不能为空。': 'The student password cannot be empty.',
  '保存新密码': 'Save New Password',
  '两次输入的新密码不一致': 'The new passwords do not match.',
  '密码修改失败，请稍后重试': 'Password update failed. Please try again later.',
  '密码已修改，当前登录状态继续有效。': 'Password updated. Your current session remains active.',
  '数据概览': 'Data Overview',
  '个': '',
  '门': '',
  '项': '',
  '份': '',
  '分钟': 'min',
  '至': 'to',
  '不限时': 'No Time Limit',
  '暂无': 'None',
  '返回': 'Back',
  '取消': 'Cancel',
  '关闭': 'Close',
  '保存': 'Save',
  '展开': 'Expand',
  '收起': 'Collapse',
  '加载中…': 'Loading…',
  '正在加载…': 'Loading…',
  '统计中…': 'Calculating…',
  '计算中': 'Calculating',
  '未作答': 'Not Answered',
  '未生成': 'Not Generated',
  '来源不完整': 'Incomplete Sources',
  '待评价': 'Pending Evaluation',
  '草稿': 'Draft',
  '已发布': 'Published',
  '已结束': 'Ended',
  '叮': 'Ding',
  '（隐藏）': ' (Hidden)',
  '分': 'pts',
  '操作失败，请稍后重试': 'Operation failed. Please try again later.',
  '网络连接失败，请稍后重试': 'Network connection failed. Please try again later.',
  '判题服务繁忙，请稍后重试': 'The grading service is busy. Please try again shortly.',
  '判题服务暂时不可用，请联系管理员': 'The grading service is temporarily unavailable. Please contact an administrator.',
  '编程题判题环境未启用': 'The programming grader is not enabled.',
  '未找到 Docker，编程题判题环境不可用': 'The programming grading environment is unavailable.',
  'Docker 未启动，编程题判题环境不可用': 'The programming grading environment is unavailable.',
  '无法连接编程题判题环境': 'Unable to connect to the programming grading environment.',
  '运行超时': 'Execution timed out.',
  '判题容器返回了无效结果': 'The grading container returned an invalid result.',
  '判题容器返回的测试结果数量异常': 'The grading container returned an unexpected number of test results.',
  '判题容器返回了无效测试结果': 'The grading container returned invalid test results.',
  '请求失败': 'Request failed',
  '导出失败': 'Export failed',
}

type PatternTranslation = [RegExp, (...matches: string[]) => string]

const patterns: PatternTranslation[] = [
  [/^(铜章|银章|金章|待启程) · 已收集 (\d+)\/(\d+)$/, (_all, tier, count, total) => `${translations[tier] ?? tier} · ${count}/${total} collected`],
  [/^累计 (\d+) 枚$/, (_all, count) => `${count} total`],
  [/^\+(\d+) 分\/次$/, (_all, points) => `+${points} pts each`],
  [/^(.+) · 已收集 (\d+)\/(\d+)$/, (_all, tier, count, total) => `${tier} · ${count}/${total} collected`],
  [/^你好，(.+)$/, (_all, name) => `Hello, ${name}`],
  [/^(\d+) 个待完成$/, (_all, count) => `${count} pending`],
  [/^(\d+) 个可挑战$/, (_all, count) => `${count} available`],
  [/^(\d+) 个知识点$/, (_all, count) => `${count} knowledge points`],
  [/^(\d+) 个可用知识点$/, (_all, count) => `${count} available knowledge points`],
  [/^(\d+) 个班级$/, (_all, count) => `${count} classes`],
  [/^(\d+) 人 · (\d+) 门课$/, (_all, students, courses) => `${students} students · ${courses} courses`],
  [/^(\d+) 门课程$/, (_all, count) => `${count} courses`],
  [/^(\d+) 人$/, (_all, count) => `${count} students`],
  [/^(\d+) 项$/, (_all, count) => `${count} items`],
  [/^(\d+)\/(\d+) 已提交$/, (_all, submitted, expected) => `${submitted}/${expected} submitted`],
  [/^(\d+) 次最新作答通过$/, (_all, count) => `${count} latest attempts passed`],
  [/^(\d+) 场考勤$/, (_all, count) => `${count} attendance sessions`],
  [/^(\d+) 条评价$/, (_all, count) => `${count} evaluations`],
  [/^更新于 (.+)$/, (_all, date) => `Updated ${date}`],
  [/^(.+)的个人成长档案$/, (_all, name) => `${name}'s Growth Profile`],
  [/^(.+) · 仅展示当前筛选范围内的数据$/, (_all, value) => `${value} · Data is limited to the current filters`],
  [/^(\d+) 个已发布周期$/, (_all, count) => `${count} published cycles`],
  [/^(\d+)\/(\d+) 项 · (\d+) 分钟$/, (_all, completed, total, minutes) => `${completed}/${total} items · ${minutes} min`],
  [/^(\d+)\/(\d+) 关$/, (_all, completed, total) => `${completed}/${total} levels`],
  [/^★ (\d+) · (\d+) 积分$/, (_all, stars, points) => `★ ${stars} · ${points} points`],
  [/^收到 (\d+) 份有效互评$/, (_all, count) => `${count} valid peer reviews received`],
  [/^最近 (\d+) 个周期$/, (_all, count) => `Latest ${count} cycles`],
  [/^最近 (\d+) 项$/, (_all, count) => `Latest ${count} items`],
  [/^最近 (\d+) 次$/, (_all, count) => `Latest ${count} attempts`],
  [/^最近 (\d+) 条$/, (_all, count) => `Latest ${count} records`],
  [/^共 (\d+) 条$/, (_all, count) => `${count} records`],
  [/^(.+) · 学生端$/, (_all, value) => `${value} · Student`],
  [/^智谱 AI · (.+)$/, (_all, value) => `Zhipu AI · ${value}`],
  [/^已批改 (.+) 分$/, (_all, score) => `Graded · ${score}`],
  [/^已通过 (.+)%$/, (_all, score) => `Passed · ${score}%`],
  [/^未通过 (.+)%$/, (_all, score) => `Not passed · ${score}%`],
  [/^已尝试 (\d+) 次 · 不限次数$/, (_all, count) => `${count} attempts · Unlimited`],
  [/^(\d+) 题 · 通关线 (.+)% · 不限次数$/, (_all, count, score) => `${count} questions · Pass score ${score}% · Unlimited attempts`],
  [/^及格 (.+)% · 作答次数不限 · 截止 (.+)$/, (_all, score, date) => `Pass score ${score}% · Unlimited attempts · Due ${date}`],
  [/^不限次数 · (.+)$/, (_all, date) => `Unlimited attempts · ${date}`],
  [/^得分：(.+)$/, (_all, score) => `Score: ${score}`],
  [/^截止 (.+)$/, (_all, date) => `Due ${date}`],
  [/^及格 (.+)%$/, (_all, score) => `Pass score ${score}%`],
  [/^(.+) · (.+) · 截止 (.+)$/, (_all, course, className, date) => `${course} · ${className} · Due ${date}`],
  [/^(.+) · 建议 (\d+) 分钟 · 截止 (.+)$/, (_all, className, minutes, date) => `${className} · Suggested ${minutes} min · Due ${date}`],
  [/^(\d+)\/(\d+) 完成 · 平均 (.+)%$/, (_all, done, total, average) => `${done}/${total} completed · Average ${average}%`],
  [/^(\d+) 题 · 通关线 (.+)%$/, (_all, count, score) => `${count} questions · Pass score ${score}%`],
  [/^(.+) 分$/, (_all, score) => `${score} pts`],
  [/^测试通过 (\d+)\/(\d+)，本题得分 (.+)\/(.+)$/, (_all, passed, total, score, points) => `${passed}/${total} tests passed · ${score}/${points} pts`],
  [/^难度 (\d+)\/5$/, (_all, level) => `Difficulty ${level}/5`],
  [/^当前附件：(.+)（(.+)）$/, (_all, name, size) => `Current attachment: ${name} (${size})`],
  [/^剩余 (\d+) 次$/, (_all, count) => `${count} attempts remaining`],
  [/^建议 (\d+) 分钟$/, (_all, count) => `Suggested: ${count} min`],
  [/^(\d+) 分钟$/, (_all, count) => `${count} min`],
  [/^(\d+) 小时 (\d+) 分钟$/, (_all, hours, minutes) => `${hours} hr ${minutes} min`],
  [/^最多 (\d+) 次$/, (_all, count) => `Up to ${count} attempts`],
  [/^(\d+) 题$/, (_all, count) => `${count} questions`],
  [/^第 (\d+) 次$/, (_all, count) => `Attempt ${count}`],
  [/^第 (\d+) 关$/, (_all, count) => `Level ${count}`],
  [/^通关线 (\d+(?:\.\d+)?)%$/, (_all, score) => `Pass score ${score}%`],
  [/^通关成功 · (.+)$/, (_all, stars) => `Cleared · ${stars}`],
  [/^本次获得 (\d+) 积分。每道题的判分与解析如下：$/, (_all, points) => `You earned ${points} points. Grading and explanations are shown below:`],
  [/^(\d+) 关$/, (_all, count) => `${count} levels`],
  [/^二星 (.+)% · 三星 (.+)%$/, (_all, two, three) => `2 stars ${two}% · 3 stars ${three}%`],
  [/^(\d+)\/([0-9]+) 关 · ★ (\d+)$/, (_all, done, total, stars) => `${done}/${total} levels · ★ ${stars}`],
  [/^已连接 · (.+)$/, (_all, model) => `Connected · ${model}`],
  [/^你 · (.+) · (.+)$/, (_all, context, time) => `You · ${context} · ${time}`],
  [/^AI 学习助手 · (.+)$/, (_all, model) => `AI Learning Assistant · ${model}`],
  [/^Ctrl \+ Enter 发送 · 最多 (\d+) 字$/, (_all, count) => `Ctrl + Enter to send · ${count} characters max`],
  [/^较上期 上升 (.+)$/, (_all, value) => `Up ${value} from last cycle`],
  [/^较上期 下降 (.+)$/, (_all, value) => `Down ${value} from last cycle`],
]

export function translateStudentText(source: string, locale: StudentLocale = studentLocale.value) {
  if (locale === 'zh-CN' || !source) return source
  const leading = source.match(/^\s*/)?.[0] ?? ''
  const trailing = source.match(/\s*$/)?.[0] ?? ''
  const value = source.trim()
  if (!value) return source
  const exact = translations[value]
  if (exact !== undefined) return `${leading}${exact}${trailing}`
  for (const [pattern, replacement] of patterns) {
    const match = value.match(pattern)
    if (match) return `${leading}${replacement(...match)}${trailing}`
  }
  return source
}

const sourceTexts = new WeakMap<Text, string>()
const appliedTexts = new WeakMap<Text, string>()
const sourceAttributes = new WeakMap<Element, Map<string, string>>()
const appliedAttributes = new WeakMap<Element, Map<string, string>>()
const translatedAttributes = ['placeholder', 'title', 'aria-label']

function translateTextNode(node: Text, locale: StudentLocale) {
  const lastApplied = appliedTexts.get(node)
  if (!sourceTexts.has(node) || (lastApplied !== undefined && node.data !== lastApplied)) {
    sourceTexts.set(node, node.data)
  }
  const translated = translateStudentText(sourceTexts.get(node) ?? node.data, locale)
  if (node.data !== translated) node.data = translated
  appliedTexts.set(node, translated)
}

function translateAttributes(element: Element, locale: StudentLocale) {
  let sources = sourceAttributes.get(element)
  let applied = appliedAttributes.get(element)
  if (!sources) {
    sources = new Map()
    sourceAttributes.set(element, sources)
  }
  if (!applied) {
    applied = new Map()
    appliedAttributes.set(element, applied)
  }
  for (const name of translatedAttributes) {
    if (!element.hasAttribute(name)) continue
    const current = element.getAttribute(name) ?? ''
    const lastApplied = applied.get(name)
    if (!sources.has(name) || (lastApplied !== undefined && current !== lastApplied)) {
      sources.set(name, current)
    }
    const translated = translateStudentText(sources.get(name) ?? current, locale)
    if (current !== translated) element.setAttribute(name, translated)
    applied.set(name, translated)
  }
}

function translateTree(root: HTMLElement, locale: StudentLocale) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  let node = walker.nextNode()
  while (node) {
    translateTextNode(node as Text, locale)
    node = walker.nextNode()
  }
  translateAttributes(root, locale)
  root.querySelectorAll('*').forEach((element) => translateAttributes(element, locale))
}

export function installStudentTranslation(root: Ref<HTMLElement | null>, active: Ref<boolean>) {
  let observer: MutationObserver | null = null
  let queued = false

  const render = () => {
    if (!root.value) return
    const locale = active.value ? studentLocale.value : 'zh-CN'
    translateTree(root.value, locale)
    document.title = locale === 'en-US' ? 'Learning Companion' : '伴学小叮当'
  }
  const schedule = () => {
    if (queued) return
    queued = true
    queueMicrotask(() => {
      queued = false
      render()
    })
  }
  const start = () => {
    if (!root.value || observer) return
    render()
    observer = new MutationObserver(schedule)
    observer.observe(root.value, {
      subtree: true, childList: true, characterData: true, attributes: true,
      attributeFilter: translatedAttributes,
    })
  }
  const stop = () => {
    observer?.disconnect()
    observer = null
  }

  watch([studentLocale, active, root], () => {
    if (!observer) start()
    schedule()
  }, { flush: 'post' })

  return { start, stop, render }
}
