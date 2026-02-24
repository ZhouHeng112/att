# 政务智能辅助平台 (ATT) — 面试备份文档

本文档用于面试前快速回顾项目细节，包括技术栈、架构、难点、流程与可扩展点。越细节越好，便于回答“你做过什么 / 难点是什么 / 怎么做的”。

---

## 一、项目概述与定位

- **项目名称**：政务智能辅助平台 (ATT)，对外可称 Workflow 工具站。
- **核心价值**：把视频/音频转成文字（语音转写），并集成 17 项政务场景工具（政策检索、条款定位、合规风险等），支持中英双语。
- **典型用户**：内部/政务场景，需要会议记录、政策查询、材料辅助等。
- **部署形态**：单机 Flask 服务 + Cloudflare Tunnel 暴露公网，无公网 IP 也可对外访问。

---

## 二、技术栈与选型理由

| 层级 | 技术 | 选型理由 |
|------|------|----------|
| Web 框架 | Flask | 轻量、路由清晰、易扩展；与现有 Python 转录模块天然契合。 |
| 语音转写 | faster-whisper | 本地推理、不依赖 OpenAI 语音 API；CTranslate2 量化，CPU 可跑；支持多语言与时间戳。 |
| 音视频处理 | ffmpeg（subprocess 调用） | 行业标准，任意格式统一转 16kHz 单声道 WAV，便于 ASR 输入。 |
| 可选增强 | OpenAI API + zhconv | 转录后 LLM 修正、繁简转换，提升可读性与准确率。 |
| 前端 | Jinja2 + Tailwind CSS + Font Awesome | 服务端渲染、无构建；Tailwind 快速搭 UI；图标统一。 |
| 公网暴露 | Cloudflare Tunnel (cloudflared) | 无需公网 IP、无需路由器端口转发；HTTPS + 域名由 Cloudflare 提供。 |
| 配置 | 环境变量 | 密钥、模型大小、端口等不入库，便于多环境部署。 |

**面试可强调**：选 faster-whisper 是为了**数据不出本机、成本可控**；选 Flask 是为了**快速迭代、与现有 Python 模块无缝集成**；选 Cloudflare Tunnel 是为了**零运维公网暴露**（适合个人/小团队）。

---

## 三、系统架构与数据流

### 3.1 整体架构

```
用户浏览器
    → Cloudflare（DNS + HTTPS）
    → cloudflared（本机进程，与 Cloudflare 长连接）
    → Flask (127.0.0.1:5000)
         ├── 静态/模板：Jinja2 + Tailwind
         ├── 转录流水线：上传 → ffmpeg → faster-whisper → 可选 LLM 修正 → 结果落盘
         └── 政务工具：/tools/<tool_key> 统一入口，按 key 分发到不同 LLM 逻辑与模板
```

- **应用不关心公网域名**：链接用 `url_for()` 生成，同一套代码本地/隧道访问一致。
- **鉴权**：除首页、转录、状态、结果、静态、视频、API、语言切换等白名单外，其余请求需 `Authorization: Bearer <API_TOKEN>`，否则 401。

### 3.2 转录端到端数据流

1. **上传**：POST /transcribe，`multipart/form-data`，文件落盘到 `uploads/`，扩展名白名单（mp4/mov/avi/mkv/flv/mp3/wav/m4a/flac），最大 500MB，超限 413。
2. **任务创建**：生成 `task_id`（uuid），在 `temp_results/` 下写 `{task_id}_status.json`（初始 status=uploading, progress=0），session 存 `transcription_task_id`，**立即 redirect 到 /status**，不阻塞请求。
3. **后台线程**：`threading.Thread(target=process_transcription, daemon=True)` 中顺序执行：
   - 更新状态：processing(10%) → converting(25%)；
   - **ffmpeg**：`ensure_wav_16k_mono()` 将原文件转成 16kHz 单声道 PCM WAV，输出到 `cache_audio/`，带路径+ mtime+size 的 hash 做缓存 key，避免同文件重复转；
   - 更新状态：transcribing(50%)；
   - **faster-whisper**：`transcribe(wav_path, model_size=MODEL_SIZE)` 返回 `{detected_language, full_text, segments}`；
   - 更新状态：refining(85%)；
   - 若为中文且配置了 OPENAI_API_KEY：调用 `refine_transcription_with_llm()`（OpenAI chat，timeout=120s），失败则保留原转录；
   - 分段文本繁转简（zhconv / to_simplified_if_traditional）；
   - 写 `{task_id}_result.json`（result、original_filename、video_url）；
   - 写 status：completed(100), result_id=task_id。
4. **前端轮询**：/status 页每 2 秒请求 `GET /api/status/<task_id>`，读 `temp_results/{task_id}_status.json`，根据 status 更新进度条与文案；completed 时跳转 /status 再被服务端 redirect 到 /result；failed 时弹窗并跳回 /transcribe。
5. **结果页**：/result 从 session 取 `transcription_result_id`（即 task_id），读 `temp_results/{result_id}_result.json`，渲染 result.html（全文 + 分段时间戳 + 若有 video_url 则内嵌视频）。
6. **视频播放**：/video/<filename> 支持 **Range 请求**（206 Partial Content），按字节区间读取并流式返回，便于大视频拖拽、省带宽。

**面试可强调**：长任务用**后台线程 + 文件状态机**，避免阻塞 HTTP；前端用**轮询**而非 WebSocket，实现简单、无状态；视频用 **Range** 支持流式播放。

---

## 四、核心功能与实现细节

### 4.1 转录流水线（核心链路）

- **mediatoaudio.ensure_wav_16k_mono**：  
  - 输入任意音视频路径，输出标准 WAV 路径。  
  - ffmpeg 参数：`-vn -ac 1 -ar 16000 -c:a pcm_s16le`。  
  - 用 `(path, mtime, size)` 的 hash 做缓存 key，命中则直接返回已存在 WAV。

- **att.transcribe**：  
  - **单例模型**：`_MODEL` 全局只加载一次 WhisperModel（device/compute_type/cpu_threads 可环境变量配置），避免每次请求都加载。  
  - **准确率/速度**：beam_size、best_of 默认 5（更准）；可设 WHISPER_BEAM_SIZE=1 加速。  
  - **initial_prompt**：可选环境变量，用于专有名词、领域词提示，提升识别准确率。  
  - 输出：detected_language、full_text、segments（每段 start/end/text）；中文自动繁转简（zhconv）。

- **refine_transcription_with_llm**：  
  - 仅当 OPENAI_API_KEY 存在且检测为中文时调用。  
  - Prompt：将转录结果交给模型“修正并使用简体中文”。  
  - timeout=120s，异常时退回原始转录，不阻塞任务。

### 4.2 政务工具统一路由

- **路由**：`/tools/<tool_key>`，GET 展示表单，POST 提交并展示结果。
- **配置**：TOOLS / TOOLS_EN 字典，key → (标题, 描述, 占位符)；tool_key 不在 TOOLS 则 404。
- **多语言**：根据 g.locale（cookie + Accept-Language）选 TOOLS 或 TOOLS_EN，同一套模板注入不同 title/desc/placeholder。
- **实现方式**：一个 view 内按 tool_key 分支，调用对应 `_xxx_llm()`，渲染对应 `tool_xxx.html`（如 policy-search → _policy_search_llm + tool_policy_search.html）。每个工具都有独立模板和返回结构（列表/对比/摘要等），便于后续接入真实 API/数据库。
- **首页**：/ 列出“转写”+ 17 个工具卡片，点击进 /tools/<tool_key>；另带简单对话区，可调用 /api/chat/recommend 用 LLM 推荐高亮工具。

### 4.3 鉴权与多语言

- **鉴权**：`@app.before_request` 中，白名单路径（/, /health, /transcribe, /result, /status, /set-locale/*, /tools/*, /api/*, /static/*, /video/*）直接放行；其余检查 `Authorization == "Bearer " + API_TOKEN`，否则 abort(401)。
- **多语言**：locale 来自 cookie（locale=zh/en）或 Accept-Language；/set-locale/<lang> 写 cookie 并 redirect 回上一页；context_processor 注入 locale 和 tr（TRANSLATIONS），模板用 tr.xxx 和 lang 切换。

### 4.4 大文件与 413

- `MAX_CONTENT_LENGTH = 500 * 1024 * 1024`（500MB），超限触发 413，errorhandler 返回 flash + redirect。

---

## 五、技术难点与解决方案（面试重点）

### 5.1 长任务不阻塞 Web 请求

- **问题**：转写可能几分钟（如 40 分钟视频约 5 分钟），不能同步等。
- **做法**：上传后只做落盘 + 写初始 status + 写 session，立刻 redirect 到 /status；真正转写在 `threading.Thread(..., daemon=True)` 里跑，通过写 `status.json` 更新进度；前端轮询 /api/status/<task_id>。
- **可补充**：若面试问“为什么不用 Celery/队列”，可答：单机、单任务并发要求不高，线程+文件状态足够简单可靠；后续若要水平扩展再考虑队列。

### 5.2 大视频上传与播放

- **上传**：500MB 限制；保存到 uploads/，视频保留（非视频格式在 after_this_request 里删掉），避免占盘。
- **播放**：/video/<filename> 解析 `Range` 头，按 byte_start–byte_end 用 generator 分块读文件，返回 206 + Content-Range + Accept-Ranges，支持拖拽与断点续传。

### 5.3 模型加载与预热

- **问题**：首次请求再加载 Whisper 会卡很久。
- **做法**：att 里单例 `_MODEL`；app 启动时若 PRELOAD_MODEL_ON_START=1 则调用 `preload_model(MODEL_SIZE)`；另有一个 before_request 的“双保险”预热（仅执行一次），避免未预加载时首个请求卡住。

### 5.4 准确率与速度的权衡

- **可调参数**：WHISPER_MODEL_SIZE（tiny/base/small/medium）、WHISPER_BEAM_SIZE、WHISPER_BEST_OF、WHISPER_CPU_THREADS、WHISPER_INITIAL_PROMPT；WHISPER_DEVICE=cuda 在有 N 卡时可大幅加速。
- **实际取舍**：默认 small + beam 5 偏准确；要速度可 base + beam 1；长视频在 UI 上提示“约 10 分钟视频约 1～2 分钟，30～40 分钟约 5 分钟”等，避免用户误以为卡死。

### 5.5 LLM 调用超时与失败

- **问题**：OpenAI 修正阶段若卡住会导致任务一直不完成。
- **做法**：client.chat.completions.create(..., timeout=120.0)；异常时 catch 并返回原转录，不抛错；失败时把 error 写入 status（最多 500 字），前端可展示。

### 5.6 公网访问（无公网 IP）

- **问题**：本机只有内网 IP，外网无法直接访问。
- **做法**：Cloudflare Tunnel；本机跑 cloudflared，配置 ingress：公网域名 → http://127.0.0.1:5000；用户访问域名时流量经 Cloudflare 到本机，应用无感。
- **细节**：应用不写死域名，不依赖 BASE_URL；隧道与业务解耦，多项目可共用同一隧道、不同 hostname 指不同端口。

### 5.7 密钥不入库

- **问题**：GitHub 会扫描 push，含 API Key 会拒绝。
- **做法**：API_TOKEN、OPENAI_API_KEY 等全部从环境变量读，默认空或占位；test_api.py 也改为 os.getenv；若历史提交曾带密钥，需从历史中移除并 force push（或撤销密钥）。

---

## 六、完成项目的整体流程（可答“项目从无到有怎么做的”）

1. **需求**：内部需要“会议/录音转文字”+ 若干政务类小工具，希望本地部署、数据可控、能对外提供访问。
2. **技术选型**：Python 生态（Flask + faster-whisper + ffmpeg），前端用模板 + Tailwind 快速出活，公网用 Cloudflare Tunnel。
3. **模块拆分**：  
   - mediatoaudio：只负责“任意音视频 → 16k 单声道 WAV”；  
   - att：只负责“WAV → 结构化转录结果”，模型单例与预热；  
   - app：路由、鉴权、上传、后台任务、状态机、结果页、政务工具分发、LLM 调用。
4. **实现顺序**：先做转写链路（上传→转 WAV→转写→结果页），再做状态轮询与进度；然后加 LLM 修正、繁简、多语言；最后做 17 个工具的统一路由与各工具 LLM 逻辑和模板。
5. **体验优化**：长任务提示、OpenAI 超时、视频 Range、模型预热、准确率/速度环境变量。
6. **部署**：本机跑 Flask + cloudflared，配置隧道与 Public Hostname；密钥与配置全部环境变量。
7. **上线后**：根据实际使用调 Whisper 参数（如 base vs small、beam_size），并写文档（如 NETWORK_AND_TUNNEL_REFERENCE、README、本面试备份）。

---

## 七、可扩展点与面试可说的“后续优化”

- **水平扩展**：转录任务放入 Redis/RabbitMQ 队列，多 worker 消费；状态从文件改为 Redis，便于多实例。
- **存储**：上传文件与结果可迁到 OSS/S3，temp_results 改为数据库或对象存储。
- **转写**：GPU 服务器上设 WHISPER_DEVICE=cuda；或接入云端 ASR API 做备选。
- **政务工具**：各 `_xxx_llm` 改为调真实政策库/流程引擎 API，模板只做展示。
- **安全**：API_TOKEN 可改为 JWT 或 OAuth；敏感接口加频率限制。
- **运维**：Flask 换 gunicorn/uwsgi；日志与监控（如 Prometheus）；CI/CD 自动部署。

---

## 八、文件与目录结构（便于答“项目结构”）

```
att/
├── app.py              # Flask 入口：路由、鉴权、转录流程、政务工具、LLM 调用
├── att.py              # 转录核心：WhisperModel 单例、transcribe()、繁简
├── mediatoaudio.py     # 音视频 → 16k 单声道 WAV（ffmpeg + 缓存）
├── requirements.txt    # flask, werkzeug, faster-whisper, openai, zhconv
├── templates/          # Jinja2：base, index, transcribe, status, result, tool_*.html
├── static/             # 静态资源
├── uploads/            # 上传文件（gitignore）
├── cache_audio/        # 转换后 WAV 缓存（gitignore）
├── temp_results/       # 任务 status/result JSON（gitignore）
└── docs/               # 网络/隧道说明、本面试备份
```

---

## 九、常见面试问题与简短回答

- **这个项目你负责哪块？**  
  全栈：后端 Flask、转录链路（att + mediatoaudio）、前端模板与轮询、Cloudflare 隧道配置与文档；17 个政务工具的统一路由与部分 LLM 逻辑。

- **最难的点是什么？**  
  长任务不阻塞（后台线程 + 文件状态 + 前端轮询）、大视频上传与 Range 播放、以及准确率与速度的可配置权衡（模型/beam/线程数/GPU）。

- **为什么用 faster-whisper 不用 OpenAI 的语音 API？**  
  数据不出本机、成本可控、可离线；faster-whisper 本地量化后 CPU 也能在可接受时间内完成（如 40 分钟视频约 5 分钟）。

- **怎么保证转录结果质量？**  
  默认 small 模型 + beam 5；可选 OpenAI 对全文做一次“修正并简体化”；支持 initial_prompt 提升专有名词；繁简统一用 zhconv。

- **公网怎么访问的？**  
  Cloudflare Tunnel：本机跑 cloudflared，把公网域名指到 127.0.0.1:5000，应用无感，无需公网 IP 和端口转发。

按需从本文档里抽“项目概述 + 技术栈 + 一两个难点 + 流程”组织成 2～3 分钟口述即可。
