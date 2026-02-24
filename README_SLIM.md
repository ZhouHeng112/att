# 政务智能辅助平台 - 精简版说明

本目录为**精简版**代码包，保留全部功能与技术细节，但不包含以下大体积内容，因此压缩包仅数 MB：

## 打包时已排除（避免 500MB+）

| 目录/文件 | 说明 |
|-----------|------|
| `venv/` | Python 虚拟环境（依赖通过 requirements.txt 安装） |
| `uploads/` | 用户上传的视频/音频（运行时会自动创建） |
| `cache_audio/` | 转换后的 WAV 缓存（运行时会自动创建） |
| `temp_results/` | 转录任务临时结果（运行时会自动创建） |
| `__pycache__/`、`*.pyc` | Python 字节码缓存 |

## 快速恢复完整运行环境

```bash
# 1. 创建虚拟环境并安装依赖
python3 -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 2. 创建空目录（若不存在）
mkdir -p uploads cache_audio temp_results

# 3. 启动 Web 服务
python app.py
# 或: flask run
```

## 功能与技术点一览（均包含在精简版中）

- **Web 服务**：Flask，路由、鉴权、静态文件、视频 Range 流式
- **视频/音频转文本**：上传 → ffmpeg 转 WAV → faster-whisper 转录 → 可选 LLM 修正 → 繁简转换 → 分段详情
- **17 项政务工具**：政策检索、条款定位、口径校验、来源标注、版本对比、材料结构、要点提炼、合规风险、多源整合、流程指引、卡点提示、材料校验、进度汇总、跨系统查询、指标口径、信息摘要、审计日志（统一路由 + 示例逻辑，可接真实 API）
- **前端**：Tailwind、Font Awesome、底纹背景、工具卡片与工具页模板
- **配置**：环境变量（OPENAI_API_KEY、WHISPER_MODEL_SIZE 等）

## 重新打精简包（在本机执行）

```bash
chmod +x make_slim_package.sh
./make_slim_package.sh
```

会生成 `att_slim_YYYYMMDD.zip`，仅含源码与资源，体积小且能代表全部技术细节。
