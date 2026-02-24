<p align="center">
  <strong>政务智能辅助平台</strong> · <em>ATT</em><br>
  <sub>Government Assistant Platform</sub>
</p>

<p align="center">
  <a href="https://api.cuberflow.com"><strong>🔗 Cuberflow · 在线体验 / Live Demo</strong></a>
</p>

<p align="center">
  <a href="https://api.cuberflow.com">https://api.cuberflow.com</a>
</p>

---

## 中文版

### 项目介绍

**政务智能辅助平台（ATT）** 是面向政务与办公场景的轻量级 Web 应用：上传视频或音频即可自动转成带时间戳的文本，并集成 **17 项政务工具**（政策检索、条款定位、合规风险提示、材料结构辅助等），支持中英界面切换。转录基于本地 **faster-whisper**，数据可完全留在本机；可选接入 **OpenAI** 对转写结果做一次修正与润色。

### 核心功能

- **视频 / 音频转文本**：支持 mp4、mov、mp3、wav、m4a、flac 等；自动提取音频 → 转 16kHz 单声道 WAV → 本地 Whisper 转写 → 可选 LLM 修正与繁简统一；输出全文与分段时间戳，可配合原视频播放。
- **17 项政务工具**：政策智能检索、条款精准定位、口径一致校验、来源可信标注、版本演变对比、材料结构辅助、内容要点提炼、合规风险提示、多源材料整合、流程智能指引、业务卡点提示、材料完整校验、进度状态汇总、跨系统数据查询、指标口径说明、信息汇总摘要、审计日志追溯；统一入口，可接 LLM 或后续对接真实 API。
- **多语言与体验**：中英界面（Cookie + 浏览器语言）；长任务异步与进度轮询；大视频 Range 流式播放；通过环境变量在「更准」与「更快」之间权衡。

### 优势

- **数据可控**：转写在本机完成，无需把音视频上传到第三方 ASR，适合对数据敏感的场景。
- **成本可控**：不依赖按量计费的语音 API；可选 OpenAI 仅用于修正文本，用量小。
- **功能集中**：转写与政务工具在一个站点内完成。
- **部署灵活**：单机即可运行；配合 Cloudflare Tunnel 可在无公网 IP 下提供 HTTPS 访问。
- **可扩展**：政务工具统一路由与配置，便于后续接入真实政策库或流程引擎。

### 局限与取舍

- **性能依赖本机**：转录在 CPU 上跑，长视频需数分钟；可选用更小模型或 GPU 加速。
- **政务工具为演示逻辑**：当前多为 LLM 示例结果，未对接真实政策库；架构已预留接口。
- **非高可用**：单进程、任务状态存本地文件，适合小团队；扩展需引入队列与共享状态。

---

## English

### About

**ATT (Government Assistant Platform)** is a lightweight web app for government and office use: upload video or audio to get timestamped transcripts, and use **17 government-oriented tools** (policy search, clause location, compliance risk, document structure, etc.) with **Chinese / English** UI. Transcription runs locally with **faster-whisper** so data can stay on your machine; you can optionally use **OpenAI** to refine and polish the raw transcript.

### Features

- **Video / Audio → Text**: Supports mp4, mov, mp3, wav, m4a, flac. Pipeline: extract audio → 16kHz mono WAV → local Whisper → optional LLM refinement and simplified Chinese; output full text and segment timestamps, with optional video playback.
- **17 Government Tools**: Policy search, clause locator, caliber verification, source annotation, version comparison, document structure, content summary, compliance risk, material merge, process guide, bottleneck alert, material verification, progress summary, cross-system query, indicator caliber, info summary, audit log; unified entry, LLM-backed or ready for real APIs.
- **i18n & UX**: Chinese / English UI; async long tasks with progress polling; Range-based streaming for large videos; env vars to trade off accuracy vs speed.

### Advantages

- **Data under your control**: Transcription runs locally; no need to send audio to third-party ASR.
- **Predictable cost**: No per-minute speech API; optional OpenAI only for refining text.
- **All-in-one**: Transcription and government tools in a single site.
- **Flexible deployment**: Runs on a single machine; Cloudflare Tunnel enables public HTTPS without a public IP.
- **Extensible**: Unified route and config for tools; easy to plug in real policy DBs or workflow engines.

### Limitations & Trade-offs

- **Throughput depends on your machine**: Long files take minutes on CPU; smaller models or GPU can speed things up.
- **Government tools are demo logic**: Most use LLM-generated examples; real backend integration is for later.
- **Not HA by default**: Single process, file-based task state; scale-out would need queues and shared state.

---

## Tech Stack · 技术栈

*Flask · faster-whisper · ffmpeg · OpenAI API (optional) · Jinja2 · Tailwind CSS · Cloudflare Tunnel*

## Quick Start · 快速开始

```bash
pip install -r requirements.txt
export API_TOKEN="your-token"
python app.py
```

详见 [docs](docs/) 获取部署与配置说明。  
See [docs](docs/) for deployment and configuration.

---

<p align="center"><sub>© 2026 · 政务智能辅助平台 ATT</sub></p>
