# 政务智能辅助平台 (ATT)

视频/音频上传 → 转写为文本，并集成 17 项政务工具（政策检索、条款定位、合规风险等）。Flask + faster-whisper + 可选 OpenAI 修正。

## 运行要求

- Python 3.10+
- [ffmpeg](https://ffmpeg.org/)（系统已安装并加入 PATH）
- 可选：OpenAI API Key（用于转录结果 LLM 修正）

## 快速开始

```bash
# 克隆后进入目录
cd att

# 虚拟环境与依赖
python3 -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 环境变量（按需设置）
export API_TOKEN="your-api-token"              # 接口鉴权，必设
export OPENAI_API_KEY="sk-..."                # 可选，用于转录结果修正
# export WHISPER_MODEL_SIZE=small              # 默认 small，可改 base/tiny 加速
# export WHISPER_BEAM_SIZE=5                   # 默认 5 更准，可改 1 加速

# 启动
python app.py
```

浏览器访问 `http://127.0.0.1:5000`。公网访问可配合 [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-apps/)（见 `docs/NETWORK_AND_TUNNEL_REFERENCE.md`）。

## 主要功能

- **视频/音频转文本**：上传后自动转 WAV → faster-whisper 转写 → 可选 OpenAI 修正 → 繁简转换
- **17 项政务工具**：政策检索、条款定位、口径校验、来源标注、版本对比、材料结构、要点提炼、合规风险等（统一路由，可接真实 API）

## 配置说明

| 环境变量 | 说明 |
|----------|------|
| `API_TOKEN` | 接口鉴权，建议设置 |
| `OPENAI_API_KEY` | 可选，用于转录结果 LLM 修正 |
| `OPENAI_BASE_URL` | 可选，默认 OpenAI 官方 |
| `WHISPER_MODEL_SIZE` | 模型：tiny / base / small（默认）/ medium |
| `WHISPER_BEAM_SIZE` | 解码束宽，默认 5（更准），1 更快 |
| `WHISPER_CPU_THREADS` | CPU 线程数，0 为自动 |
| `WHISPER_INITIAL_PROMPT` | 可选，提示词提升专有名词准确率 |

## 许可证

见项目根目录 LICENSE 文件（如有）。
