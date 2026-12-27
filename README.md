# 伴学小叮当

Vue + Django 教学平台，当前正在按 [开发规范](agent.md) 分阶段建设。

界面升级方案见 [UI 升级实施计划](docs/UI升级实施计划.md)。当前登录后页面采用与参考部署项目一致的“深蓝侧边栏 + 浅色数据工作区”信息架构，但所有指标和业务内容均来自 Django API 与数据库，不使用静态演示数据。

## 已可使用

- Vue 首页、登录页、工作台，以及班级、学生账号、课程与知识点管理页；
- Django Session 登录、退出、当前用户、修改密码及健康检查 API；
- 教师注册后等待管理员审核，以及管理员、教师、学生角色档案与账号状态检查；
- 班级创建、编辑、启停，学生账号创建、搜索、启停、重置密码与管理员删除；
- CSV/XLSX 学生导入预览、逐行校验和事务确认，支持已有学生加入班级；
- 课程创建、编辑、启停和班级绑定；课程内容按一级章节、二级任务、三级知识点组织，支持同级排序、自动生成 `1.1.1` 编号、课时设置、发布和删除；
- 作业草稿/发布/关闭、班级提交进度、学生文本或附件提交、单份与事务性批量评分、评语回显；
- 课前预习支持一次选择多个班级，保存草稿时保留选择。发布后可追加同课程的启用班级。教师列表按任务合并展示，修改内容和截止时间会同步到各班，进度、笔记、疑问、时长和 Excel 导出按班独立，关闭一个班级不影响其他班级。升级时执行 `python manage.py migrate`，旧任务保留原编号和学生记录。
- 正式练习采用“保存草稿 → 配置题目 → 发布”的流程，发布前必须关联已发布的三级知识点且至少包含一道有效题目；产生学生作答后锁定题目和关键判分规则，并支持学生查看历次作答；
- 闯关主题关联一个课程三级知识点；单选、多选、判断、填空、简答和 Python 编程题支持多次闯关、确定性自动判分、部分得分、答案解析和班级作答统计；
- 练习和闯关共用 [Python 编程题试运行和判分流程](docs/编程题联调.md)，教师可用参考代码验证全部用例，学生可按报错行定位问题。
- 考勤场次创建、教师“开始上课”、15 秒动态二维码、学生网站/微信小程序签到、迟到判断、请假申请与审核、教师补记，以及关闭时自动缺勤结算；
- 独立 `miniapp/` 原生微信小程序工程，支持学生首次账号绑定、后续微信自动登录、扫码签到、考勤与请假、作业提交和成绩反馈；
- 教师学生管理页展示微信绑定与最近登录状态，支持解除绑定并立即撤销该学生的小程序令牌；
- 评价周期与维度权重配置、学生按学号完成同班匿名互评、教师评价、小叮当基于预习/作业/练习/考勤生成可追溯草稿、教师审核发布、学生复核、历史版本、全班进度看板和五类 Excel 明细导出；
- 学情分析与数据看板，按账号权限实时汇总作业、练习、考勤和评价，支持班级/课程/学生筛选、课程对比、学习预警、个人建议与最近学习动态；
- 教师行为关联中心，统一记录教师配置与学生签到、预习、练习、闯关、作业、AI和评价行为；支持按主体、课程、班级、知识点、结果及日期筛选，并按勾选字段导出Excel；
- 智谱 AI / 硅基流动兼容的课程知识问答、课程权限隔离、基础脱敏、引用依据和调用审计；
- 学生错题自动触发 AI 辅导，保存错因分析、课程知识点推荐、针对性自测题与复习建议，并对可确定的分数运算执行规则验算；学生可在同一次错题辅导内继续追问，系统有界带入错题、知识点和最近对话，并保留脱敏后的调用审计；
- 作业附件使用私有存储，校验扩展名、MIME、实际文件签名、10 MB 上限和 SHA-256，下载时重新鉴权；
- 管理员可管理全部数据，教师仅管理自己的班级、学生和课程，学生只读本人所属内容；
- SimpleUI 管理后台，使用同源 iframe 安全策略。

AI 课程知识问答和错题辅导已经接入，可选择智谱 AI 或硅基流动并配置对应密钥和模型；基础学情分析与独立行为事件已经接入，后续仍需扩展学期快照和教师内容生成。本地默认使用 SQLite；生产环境已提供 MySQL 配置并禁止误用 SQLite。为控制 2 核 2G 单机资源，AI 与 Docker 判题目前使用跨进程单并发保护和快速背压，Redis/Celery 尚未作为常驻依赖接入。动态扫码签到不依赖 Redis 或 WebSocket，教师页面使用有界轮询，页面隐藏或退出课堂模式后自动停止。

## 本地运行

需要 Python 3.12+ 和 Node.js。PowerShell 命令：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate

Set-Location frontend
npm ci
npm run typecheck
npm run build
Set-Location ..

.\.venv\Scripts\python.exe manage.py runserver
```

访问 `http://127.0.0.1:8000/`，管理后台位于 `/admin/`。管理员或教师登录后，可从工作台进入基础管理、`/analytics/`、`/attendance/`、`/homework/`、`/practice/` 和 `/evaluation/`；学生也可进入学情分析页查看个人数据与建议。前端开发时可在 `frontend` 目录运行 `npm run dev`，Vite 会将 `/api` 代理到 Django 的 8000 端口。

行为关联中心位于 `/behavior-events/`。历史业务记录不会在迁移时自动写入行为表；先运行 `python manage.py backfill_behavior_events` 预览数量，确认数据库备份后再运行 `python manage.py backfill_behavior_events --apply`。命令使用幂等键，重复执行不会重复创建事件，也不会修改原业务记录。

网页端练习和闯关默认使用浏览器 Pyodide 试运行。含编程题的正式提交进入数据库队列，可查询位置和判分进度。教师试运行、学生选用服务器试运行和正式判分都在 Docker 内完成，单机跨进程限制同时运行一个判题容器。默认 `python:3.12-alpine` 镜像仅提供基础 Python，默认限制 0.5 CPU、64 MB 内存、64 个进程和 8 秒超时。数据分析课程可使用 [NLP 判题镜像](deploy/nlp-judge.Dockerfile)，部署和回滚步骤见[编程题联调](docs/编程题联调.md)。

学生批量导入支持 `.csv` 和 `.xlsx`。表头可使用 `username/用户名`、`display_name/姓名`、`student_number/学号`、`password/初始密码`；确认前必须通过预览校验，单次最多 500 行、2 MB。

开发模式会在首次启动时生成 `.django-secret-key`，该文件已被忽略。生产环境必须设置 `DJANGO_DEBUG=0`、`DJANGO_SECRET_KEY` 和 `DJANGO_ALLOWED_HOSTS`；参见 [.env.example](.env.example)。

2 核 2G、40 人单班生产部署及容量验收步骤见 [部署文档](docs/2核2G部署.md)。生产部署使用 Nginx、Gunicorn 和 MySQL；仓库提供 `deploy/` 配置模板及 `scripts/capacity_test.py` 验收工具。正式练习与闯关游戏使用独立数据模型：练习保留课程成绩与错题辅导，闯关按顺序解锁并记录星级、积分和奖章；教师可从任一模块导出包含全班汇总、练习明细、错题/编程题和闯关进度的 Excel 文件。

动态二维码专项容量命令为 `python manage.py capacity_test_qr`。它会创建隔离命名的临时账号，通过真实 Nginx/Gunicorn 接口完成集中扫码，并在成功或失败后清理测试数据。

微信小程序源码统一位于 [`miniapp/`](miniapp/README.md)。正式发布前必须准备已备案 HTTPS 域名、非个人主体的小程序 AppID/Secret，并在微信公众平台配置 request 合法域名；服务器 IP 或 HTTP 地址只能用于网站临时验收，不能作为正式小程序接口域名。

## 检查

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check
.\.venv\Scripts\python.exe manage.py test
Set-Location frontend
npm run typecheck
npm run build
```
