<p align="center">
  <strong>政务智能辅助平台</strong><br>
  <em>ATT · Government Assistant Platform</em>
</p>

<p align="center">
  <sub>视频 / 音频 → 转写为文字 · 17 项政务工具一站式集成</sub><br>
  <sub>Video / Audio → Transcription · 17 government tools in one place</sub>
</p>

---

## 项目介绍 · About

**政务智能辅助平台（ATT）** 是一个面向政务与办公场景的轻量级 Web 应用：用户上传视频或音频后，可自动转成带时间戳的文本；同时提供政策检索、条款定位、合规风险提示、材料结构辅助等 **17 项政务类工具**，支持中英双语界面。转录基于本地 **faster-whisper**，数据可完全留在本机；可选接入 **OpenAI** 对转写结果做一次修正与润色，提升可读性。

**ATT** is a lightweight web app for government and office use: upload video or audio and get timestamped transcripts, plus **17 government-oriented tools** (policy search, clause location, compliance risk, document structure, etc.) with **Chinese / English** UI. Transcription runs locally with **faster-whisper** so data can stay on your machine; optionally use **OpenAI** to refine and polish the raw transcript.

---

## 核心功能 · Features

| 模块 | 说明 |
|------|------|
| **视频 / 音频转文本** | 支持 mp4 / mov / mp3 / wav / m4a / flac 等；自动提取音频 → 转 16kHz 单声道 WAV → 本地 Whisper 转写 → 可选 LLM 修正与繁简统一；输出全文 + 分段时间戳，可配合原视频播放。 |
| **17 项政务工具** | 政策智能检索、条款精准定位、口径一致校验、来源可信标注、版本演变对比、材料结构辅助、内容要点提炼、合规风险提示、多源材料整合、流程智能指引、业务卡点提示、材料完整校验、进度状态汇总、跨系统数据查询、指标口径说明、信息汇总摘要、审计日志追溯；统一入口，按场景调用 LLM 或预留对接真实 API。 |
| **多语言与体验** | 中英界面切换（Cookie + Accept-Language）；长任务异步处理与进度轮询；大视频支持 Range 流式播放；转录质量与速度可通过环境变量在「更准」与「更快」之间权衡。 |

| Module | Description |
|--------|-------------|
| **Video / Audio → Text** | Supports mp4, mov, mp3, wav, m4a, flac, etc. Pipeline: extract audio → 16kHz mono WAV → local Whisper → optional LLM refinement and simplified Chinese; output full text + segment timestamps, with optional video playback. |
| **17 Government Tools** | Policy search, clause locator, caliber verification, source annotation, version comparison, document structure, content summary, compliance risk, material merge, process guide, bottleneck alert, material verification, progress summary, cross-system query, indicator caliber, info summary, audit log; unified entry, LLM-backed or ready for real APIs. |
| **i18n & UX** | Chinese / English UI; async long-running tasks with progress polling; Range-based streaming for large videos; configurable trade-off between accuracy and speed via env vars. |

---

## 优势 · Advantages

- **数据可控**：转写核心在本地（faster-whisper），无需把音视频上传到第三方 ASR 服务，适合对数据敏感的场景。  
  *Data stays under your control: transcription runs locally, no need to send audio to third-party ASR.*

- **成本可控**：不依赖按量计费的语音 API，长音频、多任务时成本更可预测；可选 OpenAI 仅用于“修正一段文本”，用量远小于全程走语音 API。  
  *Predictable cost: no per-minute speech API; optional OpenAI is only for refining text.*

- **功能集中**：转写 + 政务工具在一个站点内完成，无需在多个系统间切换。  
  *All-in-one: transcription and government tools in a single site.*

- **部署灵活**：单机即可运行；通过 Cloudflare Tunnel 可在无公网 IP 的情况下对外提供 HTTPS 访问。  
  *Deploy anywhere: single machine is enough; Cloudflare Tunnel enables public HTTPS without a public IP.*

- **可扩展**：政务工具采用统一路由与配置表，后续可替换为真实政策库、流程引擎或数据库接口。  
  *Extensible: tools use a unified route and config; easy to plug in real policy DBs or workflow engines.*

---

## 局限与取舍 · Limitations & Trade-offs

- **性能依赖本机**：转录在 CPU 上跑（或自备 GPU 设 `WHISPER_DEVICE=cuda`），长视频（如 30–40 分钟）需数分钟；若追求极速，可选用更小模型或接受略降准确率。  
  *Throughput depends on your machine; long files take minutes on CPU; smaller models or lower accuracy can speed things up.*

- **政务工具为演示逻辑**：当前多数工具由 LLM 生成示例结果，未对接真实政策库或业务系统；架构上已预留接口，便于后续接入。  
  *Government tools are demo logic: most use LLM-generated examples; real policy/backend integration is left for later.*

- **非高可用架构**：单进程 Flask、任务状态存本地文件，适合小团队或内网；若需多实例、队列与高可用，需自行引入 Redis/队列与无状态设计。  
  *Not HA by default: single process, file-based task state; suitable for small teams; scale-out would need queues and shared state.*

---

## 技术栈 · Tech Stack

*Flask · faster-whisper · ffmpeg · OpenAI API (optional) · Jinja2 · Tailwind CSS · Cloudflare Tunnel*

---

## 快速开始 · Quick Start

克隆后安装依赖并设置环境变量即可启动；详细部署与配置见 [docs](docs/)。  
Clone, install dependencies, set env vars, and run; see [docs](docs/) for deployment details.

```bash
pip install -r requirements.txt
export API_TOKEN="your-token"
python app.py
```

---

<p align="center">
  <sub>© 2026 · 政务智能辅助平台 ATT</sub>
</p>
