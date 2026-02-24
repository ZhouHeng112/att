#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Flask Web 应用：视频/音频上传 -> 转换 -> 语音转录
使用现有的 ensure_wav_16k_mono（mediatoaudio.py）和 transcribe（att.py）
"""

import json
import os
import re
import uuid
from pathlib import Path
from flask import request, abort
from flask import (
    Flask,
    after_this_request,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)
from werkzeug.utils import secure_filename

from mediatoaudio import ensure_wav_16k_mono
from att import transcribe, preload_model

# 语言模型相关
try:
    import openai
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False

try:
    import zhconv
    HAS_ZHCONV = True
except ImportError:
    HAS_ZHCONV = False

# OpenAI 模型配置
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")  # 默认使用 gpt-4o-mini，可改为 gpt-4o 等


# -----------------------
# 配置
# -----------------------
BASE_DIR = Path(__file__).parent
UPLOAD_FOLDER = BASE_DIR / "uploads"
UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)

# 允许的文件扩展名（视频 + 音频）
ALLOWED_EXTENSIONS = {
    ".mp4",
    ".mov",
    ".avi",
    ".mkv",
    ".flv",
    ".mp3",
    ".wav",
    ".m4a",
    ".flac",
}

# 转录：small 更准、base/tiny 更快。要更准用 small（默认），要更快设 WHISPER_MODEL_SIZE=base 且 WHISPER_BEAM_SIZE=1
MODEL_SIZE = os.getenv("WHISPER_MODEL_SIZE", "small")
PRELOAD_MODEL_ON_START = os.getenv("WHISPER_PRELOAD", "1") == "1"
_PRELOADED = False  # 避免重复预热

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = "change-me-please"  # 如部署生产，请改为安全的随机值
app.config["UPLOAD_FOLDER"] = str(UPLOAD_FOLDER)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024 * 500  # 500MB 上限，按需调整
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 3600  # 静态文件缓存

API_TOKEN = os.getenv("API_TOKEN", "change-me-now")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

@app.errorhandler(413)
def request_entity_too_large(error):
    """处理文件大小超限错误"""
    flash("文件太大，请上传小于 500MB 的文件")
    return redirect(url_for('transcribe_view')), 413

# 政务工具配置：tool_key -> (标题, 描述, 输入框占位)
TOOLS = {
    "policy-search": ("政策智能检索", "支持自然语言快速检索政务政策文件。", "输入政策关键词或问题，如：企业纾困补贴申请条件"),
    "clause-locate": ("条款精准定位", "自动定位问题对应的政策条款原文。", "输入您关心的问题，如：高新技术企业认定标准"),
    "caliber-verify": ("口径一致校验", "对比不同文件中政策口径差异。", "粘贴多段政策文本，每段用空行分隔"),
    "source-annotate": ("来源可信标注", "为 AI 回答标注明确政策来源依据。", "输入问题或陈述，将为您标注政策依据来源"),
    "version-compare": ("版本演变对比", "展示政策不同版本之间的变化情况。", "输入政策名称或文号，如：XX办法（2023年修订）"),
    "material-structure": ("材料结构辅助", "辅助生成政务材料标准结构框架。", "输入材料类型，如：请示、报告、通知"),
    "content-summary": ("内容要点提炼", "从长文本中提炼核心要点信息。", "粘贴长文本，将自动提炼要点"),
    "compliance-risk": ("合规风险提示", "提示材料中可能存在的合规风险。", "粘贴待审核材料内容"),
    "material-merge": ("多源材料整合", "整合多部门材料并识别重复内容。", "粘贴多段材料，每段用---分隔"),
    "process-guide": ("流程智能指引", "提供事项办理流程及关键节点说明。", "输入办理事项名称，如：营业执照变更"),
    "bottleneck-alert": ("业务卡点提示", "提示事项办理中常见退回问题。", "输入事项名称或办理环节"),
    "material-verify": ("材料完整校验", "校验办事材料是否齐全合规。", "输入事项名称及已准备材料清单"),
    "progress-summary": ("进度状态汇总", "汇总跨系统事项办理进度状态。", "输入事项编号或关键字查询进度"),
    "cross-system-query": ("跨系统数据查询", "支持多业务系统数据统一查询。", "输入查询条件或关键词"),
    "indicator-caliber": ("指标口径说明", "展示数据指标计算口径与来源。", "输入指标名称，如：GDP增速、规上企业数"),
    "info-summary": ("信息汇总摘要", "自动生成周报月报核心摘要。", "粘贴周报/月报原文或数据要点"),
    "audit-log": ("审计日志追溯", "记录 AI 使用过程便于审计追溯。", "输入查询时间范围或操作类型"),
}

# 英文工具配置（与 TOOLS 同 key）
TOOLS_EN = {
    "policy-search": ("Policy Search", "Natural language search for government policies.", "Enter keywords or question, e.g. subsidy conditions"),
    "clause-locate": ("Clause Locator", "Locate policy clause text by question.", "Enter your question, e.g. high-tech enterprise criteria"),
    "caliber-verify": ("Caliber Verification", "Compare policy wording across documents.", "Paste multiple paragraphs, separated by blank lines"),
    "source-annotate": ("Source Annotation", "Annotate policy sources for AI answers.", "Enter question or statement for source attribution"),
    "version-compare": ("Version Compare", "Compare policy versions over time.", "Enter policy name or doc no., e.g. XX Measures (2023)"),
    "material-structure": ("Material Structure", "Generate standard structure for documents.", "Enter type, e.g. request, report, notice"),
    "content-summary": ("Content Summary", "Extract key points from long text.", "Paste long text to summarize"),
    "compliance-risk": ("Compliance Risk", "Highlight compliance risks in materials.", "Paste content to review"),
    "material-merge": ("Material Merge", "Merge multi-source materials and dedupe.", "Paste segments separated by ---"),
    "process-guide": ("Process Guide", "Guide for procedures and key steps.", "Enter procedure name, e.g. business license change"),
    "bottleneck-alert": ("Bottleneck Alert", "Common rejection reasons for procedures.", "Enter procedure or step name"),
    "material-verify": ("Material Verify", "Verify document completeness.", "Enter procedure and prepared materials"),
    "progress-summary": ("Progress Summary", "Summarize progress across systems.", "Enter case no. or keyword"),
    "cross-system-query": ("Cross-System Query", "Query across business systems.", "Enter query or keywords"),
    "indicator-caliber": ("Indicator Caliber", "Indicator definition and source.", "Enter indicator name, e.g. GDP growth"),
    "info-summary": ("Info Summary", "Generate weekly/monthly summaries.", "Paste report or data points"),
    "audit-log": ("Audit Log", "Trace AI usage for audit.", "Enter time range or operation type"),
}

LOCALE_COOKIE = "locale"


def _detect_locale() -> str:
    cookie = request.cookies.get(LOCALE_COOKIE)
    if cookie in ("zh", "en"):
        return cookie
    al = request.headers.get("Accept-Language") or ""
    for part in al.split(","):
        part = part.strip().split(";")[0].strip().lower()
        if not part:
            continue
        if part.startswith("zh"):
            return "zh"
        if part.startswith("en"):
            return "en"
    return "zh"


def _get_tr():
    return TRANSLATIONS.get(getattr(g, "locale", "zh"), TRANSLATIONS["zh"])


TRANSLATIONS = {
    "zh": {
        "site_name": "Workflow工具站",
        "nav_product": "产品",
        "nav_solution": "解决方案",
        "nav_capability": "能力与资源",
        "nav_compliance": "合规与安全",
        "nav_about": "关于我们",
        "nav_action": "行动区",
        "index_title": "政务智能辅助平台",
        "index_subtitle": "工作中遇到问题，就来这里处理",
        "footer_copy": "© 2026 Whisper Tools. Powered by Flask + faster-whisper.",
        "dialog_placeholder": "描述你的问题或需求...",
        "dialog_send": "发送",
        "back_home": "返回首页",
        "transcribe_name": "视频/音频转文本",
        "transcribe_desc": "上传视频或音频，自动提取音频并转录。",
        "lang_zh": "中文",
        "lang_en": "English",
    },
    "en": {
        "site_name": "Workflow",
        "nav_product": "Products",
        "nav_solution": "Solutions",
        "nav_capability": "Capability & Resources",
        "nav_compliance": "Compliance & Security",
        "nav_about": "About",
        "nav_action": "Action",
        "index_title": "Government Assistant Platform",
        "index_subtitle": "Get things done here",
        "footer_copy": "© 2026 Whisper Tools. Powered by Flask + faster-whisper.",
        "dialog_placeholder": "Describe your question or need...",
        "dialog_send": "Send",
        "back_home": "Back to home",
        "transcribe_name": "Video/Audio to Text",
        "transcribe_desc": "Upload video or audio to transcribe.",
        "lang_zh": "中文",
        "lang_en": "English",
    },
}


@app.before_request
def set_request_locale():
    g.locale = _detect_locale()


@app.context_processor
def inject_locale():
    return {"locale": getattr(g, "locale", "zh"), "tr": _get_tr()}


@app.route("/set-locale/<lang>")
def set_locale(lang):
    """切换语言并写 cookie，然后跳回上一页或首页。"""
    if lang not in ("zh", "en"):
        lang = "zh"
    from flask import redirect, make_response
    resp = make_response(redirect(request.referrer or url_for("index")))
    resp.set_cookie(LOCALE_COOKIE, lang, max_age=365 * 24 * 3600, samesite="Lax")
    return resp


@app.before_request
def require_token():
    # 放行首页、健康检查、转录页面、状态页面、结果页面、语言切换、政务工具页和 API
    if request.path in ["/", "/health", "/transcribe", "/result", "/status"]:
        return
    if request.path.startswith("/set-locale/"):
        return
    if request.path.startswith("/tools/"):
        return
    
    # API 路径放行
    if request.path.startswith("/api/"):
        return

    # 静态资源放行（css/js/img）
    if request.path.startswith("/static/"):
        return
    
    # 视频文件访问放行
    if request.path.startswith("/video/"):
        return

    auth = request.headers.get("Authorization", "")
    if auth != f"Bearer {API_TOKEN}":
        abort(401) 

# -----------------------
# 工具函数
# -----------------------
def allowed_file(filename: str) -> bool:
    return "." in filename and Path(filename).suffix.lower() in ALLOWED_EXTENSIONS


def to_simplified_if_traditional(text: str) -> str:
    """
    检测文本是否为繁体中文，若是则转为简体。
    若已是简体或非中文，则原样返回。
    """
    if not text or not HAS_ZHCONV:
        return text
    simplified = zhconv.convert(text, "zh-cn")
    return simplified if simplified != text else text


def _warmup_model_if_needed():
    """预热模型，避免首个请求下载模型导致“卡住”体验。"""
    global _PRELOADED
    if _PRELOADED or not PRELOAD_MODEL_ON_START:
        return
    preload_model(MODEL_SIZE)
    _PRELOADED = True


def refine_transcription_with_llm(text: str, language: str = "zh") -> str:
    """
    使用语言模型修正转录文本，提升准确性
    :param text: 原始转录文本
    :param language: 检测到的语言
    :return: 修正后的文本
    """
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return text  # 如果没有配置 OpenAI，直接返回原文本
    
    try:
        app.logger.info(f"Calling OpenAI API with model: {OPENAI_MODEL}")
        # 初始化 OpenAI 客户端
        client = openai.OpenAI(
            api_key=OPENAI_API_KEY,
            base_url=OPENAI_BASE_URL
        )
        
        # 使用用户指定的提示词
        user_prompt = f"这是我的语音转录结果，请帮我修正一下，并且使用简体中文\n\n{text}"
        app.logger.info(f"Prompt length: {len(user_prompt)}, Text length: {len(text)}")
        
        # 调用 OpenAI API（设置超时，避免网络或接口卡住导致转录一直不完成）
        response = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.3,  # 较低温度，更保守的修正
            max_tokens=4000,  # 根据文本长度调整
            timeout=120.0,  # 秒；超时后使用原始转录文本，不阻塞任务
        )
        
        refined_text = response.choices[0].message.content.strip()
        app.logger.info(f"API call successful. Refined text length: {len(refined_text)}")
        return refined_text
        
    except Exception as exc:
        app.logger.error(f"LLM refinement failed: {exc}", exc_info=True)
        return text  # 如果调用失败，返回原文本


# 模块导入时即尝试预热（保证部署后用户首个请求不等待）
if PRELOAD_MODEL_ON_START:
    try:
        _warmup_model_if_needed()
        app.logger.info("Whisper model preloaded on import: %s", MODEL_SIZE)
    except Exception as exc:  # pragma: no cover - 启动阶段失败时仅告警
        app.logger.warning("Failed to preload model on import (%s): %s", MODEL_SIZE, exc)


# -----------------------
# 路由
# -----------------------
@app.get("/health")
def health():
    return {"ok": True}

@app.route("/status")
def transcription_status():
    """检查转录状态并显示结果"""
    from flask import session, jsonify
    import json
    
    task_id = session.get('transcription_task_id')
    if not task_id:
        flash("未找到转录任务，请重新上传文件")
        return redirect(url_for('transcribe_view'))
    
    temp_dir = BASE_DIR / "temp_results"
    status_file = temp_dir / f"{task_id}_status.json"
    
    if not status_file.exists():
        flash("转录任务不存在，请重新上传文件")
        return redirect(url_for('transcribe_view'))
    
    # 读取状态
    try:
        with open(status_file, 'r', encoding='utf-8') as f:
            status_data = json.load(f)
    except Exception as e:
        app.logger.error(f"Failed to read status file: {e}")
        flash("无法读取任务状态，请重新上传文件")
        return redirect(url_for('transcribe_view'))
    
    # 如果完成，跳转到结果页面
    if status_data.get('status') == 'completed':
        result_id = status_data.get('result_id', task_id)
        session['transcription_result_id'] = result_id
        return redirect(url_for('transcription_result'))
    
    # 如果失败，显示错误
    if status_data.get('status') == 'failed':
        error_msg = status_data.get('error', '未知错误')
        flash(f"转录失败：{error_msg}")
        return redirect(url_for('transcribe_view'))
    
    # 如果还在处理中，显示状态页面
    return render_template("status.html", 
                          status=status_data.get('status', 'processing'),
                          progress=status_data.get('progress', 0),
                          task_id=task_id)

# 首页工具卡片列表（含转写）：用于大模型推荐
CHAT_TOOL_LIST = [
    ("transcribe", "视频/音频转文本", "上传视频或音频，自动提取音频并转录。"),
] + [(k, v[0], v[1]) for k, v in TOOLS.items()]


def _llm_recommend_tool(user_message: str) -> tuple[str, str]:
    """根据用户输入，用大模型推荐最匹配的一个工具，并生成一句有人情味的回复文案。返回 (tool_key, reply)。"""
    default_tool = "transcribe"
    default_reply = "可以试试「视频/音频转文本」，把会议录音或视频传上来，就能自动转成文字，省事不少～"
    if not HAS_OPENAI or not OPENAI_API_KEY or not (user_message or "").strip():
        return default_tool, default_reply
    tools_text = "\n".join(
        f"- {k}: {name}（{desc}）" for k, name, desc in CHAT_TOOL_LIST
    )
    system = """你是政务智能辅助平台里的一位贴心助手，说话自然、带点人情味，像同事在帮忙推荐小工具。
根据用户描述的需求或问题，从下面工具列表中选出最匹配的一个工具，并给用户一句简短回复。
要求：
1. 语气自然亲切，避免「您可以使用」「建议您」等刻板说法，可以适当用「试试」「可以…」「……就成」等口语。
2. 回复 1～2 句话即可，点出工具能帮上什么忙，让用户觉得被理解了、有被帮到。
3. 若需求不明确或无法匹配，就推荐「视频/音频转文本」并友好说明。
请严格按以下格式回复，共两行：
第一行：只写一个 tool_key（工具列表中每行开头的英文标识），不要任何其他字符。
第二行：给用户的那句回复，直接写中文，不要加「回复：」等前缀。"""
    user = f"工具列表：\n{tools_text}\n\n用户说：{user_message.strip()}\n\n请按两行格式回复："
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.5,
            max_tokens=150,
        )
        content = (r.choices[0].message.content or "").strip()
        lines = [s.strip() for s in content.split("\n") if s.strip()]
        key = default_tool
        reply = default_reply
        if lines:
            key = lines[0].lower().split()[0] if lines[0] else default_tool
            reply = lines[1] if len(lines) > 1 else default_reply
        valid = {k for k, _, _ in CHAT_TOOL_LIST}
        if key not in valid:
            for k in valid:
                if k in key or key in k:
                    key = k
                    break
            else:
                key = default_tool
        tool_name = next((n for k, n, _ in CHAT_TOOL_LIST if k == key), "视频/音频转文本")
        if not reply or len(reply) < 2:
            reply = f"我觉得「{tool_name}」挺适合您这个需求的，点上面卡片就能用～"
        return key, reply
    except Exception as exc:
        app.logger.warning("LLM recommend failed: %s", exc)
        return default_tool, default_reply


@app.route("/api/chat/recommend", methods=["POST"])
def api_chat_recommend():
    """API：根据用户输入推荐要高亮的工具卡片，并返回大模型的一句回复。"""
    from flask import jsonify
    data = request.get_json(silent=True) or {}
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({
            "tool_key": "transcribe",
            "tool_name": "视频/音频转文本",
            "reply": "说说您想做什么，我帮您挑个最顺手的小工具～",
        }), 200
    tool_key, reply = _llm_recommend_tool(message)
    tool_name = next((n for k, n, _ in CHAT_TOOL_LIST if k == tool_key), "视频/音频转文本")
    return jsonify({"tool_key": tool_key, "tool_name": tool_name, "reply": reply}), 200


@app.route("/api/status/<task_id>")
def api_status(task_id):
    """API：获取转录状态（用于 AJAX 轮询）"""
    import json
    from flask import jsonify
    
    temp_dir = BASE_DIR / "temp_results"
    status_file = temp_dir / f"{task_id}_status.json"
    
    if not status_file.exists():
        return jsonify({'status': 'not_found', 'progress': 0}), 404
    
    try:
        with open(status_file, 'r', encoding='utf-8') as f:
            status_data = json.load(f)
        return jsonify(status_data)
    except Exception as e:
        app.logger.error(f"Failed to read status file: {e}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route("/result")
def transcription_result():
    """显示转录结果页面"""
    from flask import session
    import json
    
    # 从 session 获取结果文件 ID
    result_id = session.get('transcription_result_id')
    if not result_id:
        # 尝试从任务ID获取
        task_id = session.get('transcription_task_id')
        if task_id:
            # 检查状态文件，看是否有结果ID
            temp_dir = BASE_DIR / "temp_results"
            status_file = temp_dir / f"{task_id}_status.json"
            if status_file.exists():
                try:
                    import json
                    with open(status_file, 'r', encoding='utf-8') as f:
                        status_data = json.load(f)
                    if status_data.get('status') == 'completed':
                        result_id = status_data.get('result_id', task_id)
                        session['transcription_result_id'] = result_id
                except Exception as e:
                    app.logger.error(f"Failed to read status file: {e}")
        
        if not result_id:
            flash("未找到转录结果，请重新上传文件")
            return redirect(url_for('transcribe_view'))
    
    # 从临时文件读取结果
    temp_dir = BASE_DIR / "temp_results"
    result_file = temp_dir / f"{result_id}_result.json"
    
    app.logger.info(f"Looking for result file: {result_file}")
    app.logger.info(f"Result file exists: {result_file.exists()}")
    
    if not result_file.exists():
        # 列出所有结果文件，帮助调试
        all_results = list(temp_dir.glob("*_result.json"))
        app.logger.warning(f"Result file not found. Available result files: {[f.name for f in all_results]}")
        flash("转录结果文件不存在，可能处理失败或已过期，请重新上传文件")
        return redirect(url_for('transcribe_view'))
    
    try:
        with open(result_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        app.logger.info(f"Successfully loaded result file: {result_file}")
        
        return render_template(
            "result.html",
            result=data['result'],
            original_filename=data['original_filename'],
            video_url=data.get('video_url'),
        )
    except Exception as e:
        app.logger.error(f"Failed to load result file {result_file}: {e}")
        flash(f"读取转录结果失败：{e}，请重新上传文件")
        return redirect(url_for('transcribe_view'))

@app.route("/video/<filename>")
def serve_video(filename):
    """提供视频文件访问（优化性能）"""
    video_path = UPLOAD_FOLDER / filename
    if video_path.exists() and video_path.is_file():
        from flask import send_file, request, Response
        import os
        
        # 根据文件扩展名设置 MIME 类型
        ext = Path(filename).suffix.lower()
        mimetype_map = {
            '.mp4': 'video/mp4',
            '.mov': 'video/quicktime',
            '.avi': 'video/x-msvideo',
            '.mkv': 'video/x-matroska',
            '.flv': 'video/x-flv',
        }
        mimetype = mimetype_map.get(ext, 'video/mp4')
        
        # 获取文件大小
        file_size = os.path.getsize(video_path)
        
        # 支持 Range 请求（视频流式播放）
        range_header = request.headers.get('Range', None)
        if range_header:
            # 解析 Range 头
            byte_start = 0
            byte_end = file_size - 1
            
            range_match = range_header.replace('bytes=', '').split('-')
            if range_match[0]:
                byte_start = int(range_match[0])
            if range_match[1]:
                byte_end = int(range_match[1])
            
            length = byte_end - byte_start + 1
            
            def generate():
                with open(video_path, 'rb') as f:
                    f.seek(byte_start)
                    remaining = length
                    while remaining:
                        chunk_size = min(8192, remaining)
                        chunk = f.read(chunk_size)
                        if not chunk:
                            break
                        remaining -= len(chunk)
                        yield chunk
            
            response = Response(generate(), 206, mimetype=mimetype, direct_passthrough=True)
            response.headers.add('Content-Range', f'bytes {byte_start}-{byte_end}/{file_size}')
            response.headers.add('Accept-Ranges', 'bytes')
            response.headers.add('Content-Length', str(length))
            response.headers.add('Cache-Control', 'public, max-age=3600')
            return response
        else:
            # 普通请求，添加缓存头
            response = send_file(video_path, mimetype=mimetype)
            response.headers.add('Accept-Ranges', 'bytes')
            response.headers.add('Cache-Control', 'public, max-age=3600')
            return response
    abort(404)

@app.route("/")
def index():
    """首页：工具卡片（按 locale 返回中/英）"""
    tr = _get_tr()
    locale = getattr(g, "locale", "zh")
    tools_list = [
        {"tool_key": "transcribe", "name": tr["transcribe_name"], "desc": tr["transcribe_desc"]},
    ]
    tools_dict = TOOLS_EN if locale == "en" else TOOLS
    for k, (name, desc, _) in TOOLS.items():
        tools_list.append({"tool_key": k, "name": tools_dict[k][0], "desc": tools_dict[k][1]})
    return render_template(
        "index.html",
        page_title=tr["index_title"],
        page_subtitle=tr["index_subtitle"],
        tools_list=tools_list,
    )


def _policy_search_llm(query: str) -> list[dict]:
    """政策智能检索：调用大模型根据自然语言查询生成政策检索结果（结构化）。"""
    if not (query or "").strip():
        return []
    fallback = [
        {"title": "相关政策文件", "doc_no": "—", "excerpt": "请接入政策库或更换查询词后重试。", "full_content": "", "source": "系统"},
    ]
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务政策检索助手。根据用户的自然语言查询，模拟生成 2～4 条相关政策检索结果。
每条结果需包含「完整版」内容：即与查询相关的条款或段落的全文，而不是简短摘要。
请严格按以下 JSON 数组格式输出，不要其他说明或 markdown 标记，只输出一个 JSON 数组：
[{"title":"政策文件全称","doc_no":"文号","excerpt":"一两句概要（用于列表预览）","full_content":"与查询相关的条款或段落完整原文，可多段、分条，尽量完整","source":"发文单位或来源"}]
full_content 要求：给出该政策中与用户问题直接相关的条款/段落的完整文字，如第几条、第几款全文，多段用换行分隔。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"用户查询：{query.strip()}\n\n请只输出一个 JSON 数组（每条务必包含 full_content 完整版内容）："},
            ],
            temperature=0.3,
            max_tokens=2000,
        )
        raw = (r.choices[0].message.content or "").strip()
        # 去掉可能的 markdown 代码块
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, list):
            return fallback
        out = []
        for item in data:
            if not isinstance(item, dict):
                continue
            full = str(item.get("full_content", "")).strip()
            excerpt = str(item.get("excerpt", "")).strip()
            if not full and excerpt:
                full = excerpt
            out.append({
                "title": str(item.get("title", "")).strip() or "政策文件",
                "doc_no": str(item.get("doc_no", "")).strip() or "—",
                "excerpt": excerpt or full[:200] + ("…" if len(full) > 200 else "") if full else "—",
                "full_content": full or "—",
                "source": str(item.get("source", "")).strip() or "—",
            })
        return out if out else fallback
    except Exception as exc:
        app.logger.warning("Policy search LLM failed: %s", exc)
        return fallback


def _clause_locate_llm(query: str) -> list[dict]:
    """条款精准定位：调用大模型根据用户问题定位对应政策条款原文（结构化）。"""
    if not (query or "").strip():
        return []
    fallback = [
        {"title": "相关政策", "doc_no": "—", "clause_ref": "—", "clause_text": "请接入政策库或更换问题后重试。", "source": "系统", "effective_date": ""},
    ]
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务条款定位助手。根据用户的自然语言问题，模拟定位到 1～3 条最相关的政策条款，并给出该条款的完整原文。
请严格按以下 JSON 数组格式输出，不要其他说明或 markdown 标记，只输出一个 JSON 数组：
[{"title":"政策文件全称","doc_no":"文号","clause_ref":"条款引用，如：第X条、第X条第X款","clause_text":"该条款的完整原文，逐字照录","source":"发文单位","effective_date":"施行日期，如：2024年1月1日"}]
要求：clause_text 必须是条款完整原文，可多段，用换行分隔。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"用户问题：{query.strip()}\n\n请只输出一个 JSON 数组："},
            ],
            temperature=0.3,
            max_tokens=1500,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, list):
            return fallback
        out = []
        for item in data:
            if not isinstance(item, dict):
                continue
            out.append({
                "title": str(item.get("title", "")).strip() or "政策文件",
                "doc_no": str(item.get("doc_no", "")).strip() or "—",
                "clause_ref": str(item.get("clause_ref", "")).strip() or "—",
                "clause_text": str(item.get("clause_text", "")).strip() or "—",
                "source": str(item.get("source", "")).strip() or "—",
                "effective_date": str(item.get("effective_date", "")).strip() or "",
            })
        return out if out else fallback
    except Exception as exc:
        app.logger.warning("Clause locate LLM failed: %s", exc)
        return fallback


def _caliber_verify_llm(content: str) -> dict:
    """口径一致校验：对比用户提供的多段政策文本，返回一致性结论与差异列表（结构化）。"""
    if not (content or "").strip():
        return {"overall": "—", "summary": "请粘贴待对比的多段政策文本。", "differences": []}
    fallback = {
        "overall": "部分一致",
        "summary": "校验暂时不可用，请检查网络或稍后重试。",
        "differences": [{"aspect": "—", "description": "—", "suggestion": "请接入大模型或重试。"}],
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务口径校验助手。用户会粘贴多段政策文本（每段之间用空行分隔）。请对比这些段落在「政策口径」上是否一致（如：适用对象、条件、标准、时限、数额等表述是否一致）。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"overall":"一致|部分一致|不一致","summary":"一段话总结各段口径对比结论","differences":[{"aspect":"差异维度，如：适用对象、补贴标准","description":"具体差异描述（哪段与哪段在何处不一致）","suggestion":"建议，如：以最新发文为准"}]}
要求：若完全一致则 overall 为「一致」且 differences 为空数组；若有差异则 overall 为「部分一致」或「不一致」，differences 中每项包含 aspect、description、suggestion。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"请对比以下多段政策文本的口径一致性：\n\n{content.strip()}\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.2,
            max_tokens=1500,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        overall = str(data.get("overall", "")).strip() or "部分一致"
        summary = str(data.get("summary", "")).strip() or "—"
        diffs = data.get("differences")
        if not isinstance(diffs, list):
            diffs = []
        out_diffs = []
        for item in diffs:
            if not isinstance(item, dict):
                continue
            out_diffs.append({
                "aspect": str(item.get("aspect", "")).strip() or "—",
                "description": str(item.get("description", "")).strip() or "—",
                "suggestion": str(item.get("suggestion", "")).strip() or "—",
            })
        return {"overall": overall, "summary": summary, "differences": out_diffs}
    except Exception as exc:
        app.logger.warning("Caliber verify LLM failed: %s", exc)
        return fallback


def _source_annotate_llm(content: str) -> list[dict]:
    """来源可信标注：根据用户问题或陈述，调用大模型返回可作为政策依据来源的列表（结构化）。"""
    if not (content or "").strip():
        return []
    fallback = [
        {"title": "政策依据", "doc_no": "—", "clause_ref": "—", "relevance": "请接入政策库或更换表述后重试。", "source": "系统"},
    ]
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务来源标注助手。根据用户的问题或陈述，列出可作为「政策依据来源」的政策文件及条款（1～5 条），并简要说明每条与用户输入之间的关联。
请严格按以下 JSON 数组格式输出，不要其他说明或 markdown 标记，只输出一个 JSON 数组：
[{"title":"政策文件全称","doc_no":"文号","clause_ref":"条款引用，如：第X条、第X条第X款","relevance":"该政策依据与用户问题/陈述的关联说明","source":"发文单位"}]
要求：relevance 需具体说明该条政策如何支撑或回应用户的表述。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"用户输入：{content.strip()}\n\n请只输出一个 JSON 数组："},
            ],
            temperature=0.3,
            max_tokens=1500,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, list):
            return fallback
        out = []
        for item in data:
            if not isinstance(item, dict):
                continue
            out.append({
                "title": str(item.get("title", "")).strip() or "政策文件",
                "doc_no": str(item.get("doc_no", "")).strip() or "—",
                "clause_ref": str(item.get("clause_ref", "")).strip() or "—",
                "relevance": str(item.get("relevance", "")).strip() or "—",
                "source": str(item.get("source", "")).strip() or "—",
            })
        return out if out else fallback
    except Exception as exc:
        app.logger.warning("Source annotate LLM failed: %s", exc)
        return fallback


def _version_compare_llm(content: str) -> dict:
    """版本演化对比：根据政策名称或文号，调用大模型返回各版本信息及版本间变化（结构化）。"""
    if not (content or "").strip():
        return {"policy_name": "", "summary": "请输入政策名称或文号。", "versions": [], "changes": []}
    fallback = {
        "policy_name": "相关政策",
        "summary": "版本信息暂时不可用，请检查网络或稍后重试。",
        "versions": [{"label": "—", "effective_date": "", "doc_no": "—"}],
        "changes": [{"change_type": "修改", "clause_ref": "—", "description": "请接入政策库或重试。"}],
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务版本对比助手。根据用户输入的政策名称或文号，模拟该政策在不同时期的版本演化情况，列出各版本（如施行日期、文号）以及版本之间的主要变化（条款新增、删除、修改等）。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"policy_name":"政策文件全称","summary":"一两句话概括版本演化情况","versions":[{"label":"版本标识如2020年版本、2023年修订","effective_date":"施行日期","doc_no":"文号"}],"changes":[{"change_type":"新增|删除|修改","clause_ref":"条款引用如第X条","description":"具体变化描述"}]}
要求：versions 按时间从旧到新排列；changes 为各版本之间的主要变化列表，每条包含 change_type、clause_ref、description。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"用户输入：{content.strip()}\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.2,
            max_tokens=1500,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        policy_name = str(data.get("policy_name", "")).strip() or "相关政策"
        summary = str(data.get("summary", "")).strip() or "—"
        vers = data.get("versions")
        if not isinstance(vers, list):
            vers = []
        out_versions = []
        for item in vers:
            if not isinstance(item, dict):
                continue
            out_versions.append({
                "label": str(item.get("label", "")).strip() or "—",
                "effective_date": str(item.get("effective_date", "")).strip() or "",
                "doc_no": str(item.get("doc_no", "")).strip() or "—",
            })
        chs = data.get("changes")
        if not isinstance(chs, list):
            chs = []
        out_changes = []
        for item in chs:
            if not isinstance(item, dict):
                continue
            out_changes.append({
                "change_type": str(item.get("change_type", "")).strip() or "修改",
                "clause_ref": str(item.get("clause_ref", "")).strip() or "—",
                "description": str(item.get("description", "")).strip() or "—",
            })
        return {"policy_name": policy_name, "summary": summary, "versions": out_versions, "changes": out_changes}
    except Exception as exc:
        app.logger.warning("Version compare LLM failed: %s", exc)
        return fallback


def _material_structure_llm(content: str) -> dict:
    """材料结构辅助：根据材料类型，调用大模型返回标准结构框架（结构化）。"""
    if not (content or "").strip():
        return {"material_type": "", "summary": "请输入材料类型。", "sections": []}
    fallback = {
        "material_type": "政务材料",
        "summary": "结构框架暂时不可用，请检查网络或稍后重试。",
        "sections": [
            {"name": "标题", "description": "由发文机关、事由、文种组成。"},
            {"name": "主送机关", "description": "顶格写主送单位。"},
            {"name": "正文", "description": "事由、依据、事项、结语。"},
            {"name": "落款与日期", "description": "发文机关、成文日期。"},
        ],
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务材料结构助手。根据用户输入的材料类型（如请示、报告、通知、函、批复等），给出该类型政务公文的**标准结构框架**，按顺序列出各部分名称及填写要点或要求。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"material_type":"材料类型名称","summary":"一两句话说明该类型材料的特点或用途","sections":[{"name":"部分名称，如：一、标题 或 二、主送机关","description":"该部分的填写要点、格式要求或注意事项"}]}
要求：sections 按公文写作顺序排列，至少 4 项，如标题、主送机关、正文（可细分为事由/依据/事项/结语）、落款与日期等。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"用户输入的材料类型：{content.strip()}\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.3,
            max_tokens=1200,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        material_type = str(data.get("material_type", "")).strip() or "政务材料"
        summary = str(data.get("summary", "")).strip() or "—"
        secs = data.get("sections")
        if not isinstance(secs, list):
            secs = []
        out_sections = []
        for item in secs:
            if not isinstance(item, dict):
                continue
            out_sections.append({
                "name": str(item.get("name", "")).strip() or "—",
                "description": str(item.get("description", "")).strip() or "—",
            })
        return {"material_type": material_type, "summary": summary, "sections": out_sections if out_sections else fallback["sections"]}
    except Exception as exc:
        app.logger.warning("Material structure LLM failed: %s", exc)
        return fallback


def _content_summary_llm(content: str) -> dict:
    """内容要点提炼：从长文本中提炼核心要点（结构化）。"""
    if not (content or "").strip():
        return {"summary_brief": "", "points": [], "word_count": 0}
    text = content.strip()
    word_count = len(text)
    fallback = {
        "summary_brief": "要点提炼暂时不可用，请检查网络或稍后重试。",
        "points": ["请接入大模型或粘贴更长文本后重试。"],
        "word_count": word_count,
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务文本提炼助手。根据用户粘贴的长文本，提炼出 3～8 条核心要点（观点、关键数据、结论、要求等），并给出一两句话的总括（可选）。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"summary_brief":"一两句话总括全文核心意思，可为空字符串","points":["要点一","要点二","要点三",...]}
要求：points 为字符串数组，每条简明扼要；要点按重要性或原文顺序排列。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"请对以下文本提炼要点：\n\n{text[:8000]}\n\n（若文本过长已截断）\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.3,
            max_tokens=1200,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        summary_brief = str(data.get("summary_brief", "")).strip()
        pts = data.get("points")
        if not isinstance(pts, list):
            pts = []
        out_points = [str(p).strip() for p in pts if str(p).strip()]
        return {
            "summary_brief": summary_brief,
            "points": out_points if out_points else fallback["points"],
            "word_count": word_count,
        }
    except Exception as exc:
        app.logger.warning("Content summary LLM failed: %s", exc)
        return {**fallback, "word_count": word_count}


def _compliance_risk_llm(content: str) -> dict:
    """合规风险提示：根据待审核材料内容，调用大模型返回可能存在的合规风险及建议（结构化）。"""
    if not (content or "").strip():
        return {"summary": "请粘贴待审核材料内容。", "risks": []}
    fallback = {
        "summary": "合规检查暂时不可用，请检查网络或稍后重试。",
        "risks": [
            {"level": "中", "description": "存在表述与上位法不一致的风险，建议核对相关条款。", "suggestion": "建议法务复核后对外使用。"},
        ],
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务合规审核助手。根据用户粘贴的待审核材料内容，识别可能存在的合规风险（如与上位法/政策表述不一致、金额/期限与最新规定不符、权限与程序问题、表述歧义等），并给出每条风险的处理建议。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"summary":"一两句话总述材料整体合规情况或需关注点","risks":[{"level":"高|中|低","description":"风险描述（具体指出问题所在）","suggestion":"处理建议"}]}
要求：risks 按风险等级从高到低排列；level 只能是 高、中、低 之一；若无明显风险可返回空数组，summary 中说明未发现明显合规问题。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"请对以下待审核材料进行合规风险提示：\n\n{content.strip()[:8000]}\n\n（若文本过长已截断）\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.2,
            max_tokens=1200,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        summary = str(data.get("summary", "")).strip() or "—"
        risks_raw = data.get("risks")
        if not isinstance(risks_raw, list):
            risks_raw = []
        out_risks = []
        for item in risks_raw:
            if not isinstance(item, dict):
                continue
            level = str(item.get("level", "")).strip()
            if level not in ("高", "中", "低"):
                level = "中"
            out_risks.append({
                "level": level,
                "description": str(item.get("description", "")).strip() or "—",
                "suggestion": str(item.get("suggestion", "")).strip() or "—",
            })
        return {"summary": summary, "risks": out_risks}
    except Exception as exc:
        app.logger.warning("Compliance risk LLM failed: %s", exc)
        return fallback


def _material_merge_llm(content: str) -> dict:
    """多源材料整合：将多段材料（用---分隔）去重合并，按来源-要点输出（结构化）。"""
    if not (content or "").strip():
        return {"summary": "请粘贴多段材料，段与段之间用 --- 分隔。", "parts": [], "duplicate_notes": [], "suggestion": ""}
    raw = content.strip()
    segments = [s.strip() for s in re.split(r"\s*---+\s*", raw) if s.strip()]
    if not segments:
        segments = [raw]
    fallback = {
        "summary": "整合暂时不可用，请检查网络或稍后重试。",
        "parts": [{"source": "材料一", "content": "内容摘要"}],
        "duplicate_notes": [],
        "suggestion": "建议按「来源-要点」结构整理成稿。",
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    numbered = "\n\n".join([f"【材料{i+1}】\n{s[:2000]}" + ("…（已截断）" if len(s) > 2000 else "") for i, s in enumerate(segments)])
    prompt = """你扮演多源材料整合助手。用户会提供多段材料（已用【材料1】【材料2】…标注），请：1）识别重复或高度相似的内容并注明；2）按来源整理为「来源-要点」结构，每部分给出该来源的要点或合并后的内容；3）给出一句成稿建议。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"summary":"一两句话说明整合结果（如共几段、是否发现重复）","parts":[{"source":"来源标识如材料1、材料2或部门A","content":"该部分整合后的要点或合并内容"}],"duplicate_notes":["重复说明，如：材料1与材料2在「XX」处表述重复"],"suggestion":"成稿建议"}"
要求：parts 按逻辑顺序排列；若无重复则 duplicate_notes 为空数组。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"请整合以下多段材料：\n\n{numbered}\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.3,
            max_tokens=2000,
        )
        raw_out = (r.choices[0].message.content or "").strip()
        if "```" in raw_out:
            raw_out = re.sub(r"```(?:json)?\s*", "", raw_out)
            raw_out = re.sub(r"```\s*$", "", raw_out)
        raw_out = raw_out.strip()
        data = json.loads(raw_out)
        if not isinstance(data, dict):
            return fallback
        summary = str(data.get("summary", "")).strip() or "—"
        prts = data.get("parts")
        if not isinstance(prts, list):
            prts = []
        out_parts = []
        for item in prts:
            if not isinstance(item, dict):
                continue
            out_parts.append({
                "source": str(item.get("source", "")).strip() or "—",
                "content": str(item.get("content", "")).strip() or "—",
            })
        dup = data.get("duplicate_notes")
        if not isinstance(dup, list):
            dup = []
        duplicate_notes = [str(x).strip() for x in dup if str(x).strip()]
        suggestion = str(data.get("suggestion", "")).strip() or ""
        return {
            "summary": summary,
            "parts": out_parts if out_parts else fallback["parts"],
            "duplicate_notes": duplicate_notes,
            "suggestion": suggestion,
        }
    except Exception as exc:
        app.logger.warning("Material merge LLM failed: %s", exc)
        return fallback


def _process_guide_llm(content: str) -> dict:
    """流程智能指引：根据办理事项名称，调用大模型返回办理流程步骤及关键节点（结构化）。"""
    if not (content or "").strip():
        return {"summary": "请输入办理事项名称。", "steps": [], "key_nodes": []}
    fallback = {
        "summary": "流程指引暂时不可用，请检查网络或稍后重试。",
        "steps": [
            {"step_no": 1, "name": "申请", "description": "线上/线下提交材料。"},
            {"step_no": 2, "name": "受理", "description": "X 个工作日内受理。"},
            {"step_no": 3, "name": "审核", "description": "业务审核。"},
            {"step_no": 4, "name": "办结", "description": "送达结果。"},
        ],
        "key_nodes": ["材料齐全", "签章完整"],
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务办事流程指引助手。根据用户输入的办理事项名称（如营业执照变更、许可证申请、备案等），给出该事项的**办理流程**（步骤顺序、每步名称与说明）以及**关键节点**（易遗漏、易退回的注意点）。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"summary":"一两句话说明该事项办理概况（如受理时限、办理方式）","steps":[{"step_no":1,"name":"步骤名称如申请、受理","description":"该步骤的说明（时限、方式、材料等）"}],"key_nodes":["关键节点一","关键节点二"]}
要求：steps 按办理顺序排列，至少 3 步；key_nodes 为字符串数组，列出 2～5 个关键注意点。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"用户输入的办理事项：{content.strip()}\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.3,
            max_tokens=1200,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        summary = str(data.get("summary", "")).strip() or "—"
        sts = data.get("steps")
        if not isinstance(sts, list):
            sts = []
        out_steps = []
        for i, item in enumerate(sts):
            if not isinstance(item, dict):
                continue
            num = item.get("step_no")
            if num is None or (isinstance(num, (int, float)) and int(num) < 1):
                num = i + 1
            else:
                num = int(num) if isinstance(num, (int, float)) else i + 1
            out_steps.append({
                "step_no": num,
                "name": str(item.get("name", "")).strip() or "—",
                "description": str(item.get("description", "")).strip() or "—",
            })
        nodes = data.get("key_nodes")
        if not isinstance(nodes, list):
            nodes = []
        key_nodes = [str(x).strip() for x in nodes if str(x).strip()]
        return {
            "summary": summary,
            "steps": out_steps if out_steps else fallback["steps"],
            "key_nodes": key_nodes if key_nodes else fallback["key_nodes"],
        }
    except Exception as exc:
        app.logger.warning("Process guide LLM failed: %s", exc)
        return fallback


def _bottleneck_alert_llm(content: str) -> dict:
    """业务卡点提示：根据事项名称或办理环节，调用大模型返回常见退回原因及自检建议（结构化）。"""
    if not (content or "").strip():
        return {"summary": "请输入事项名称或办理环节。", "bottlenecks": []}
    fallback = {
        "summary": "卡点提示暂时不可用，请检查网络或稍后重试。",
        "bottlenecks": [
            {"title": "材料问题", "description": "材料缺少必要证明或盖章不完整。", "suggestion": "对照办事指南逐项自检，使用最新表格版本。"},
        ],
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务办事卡点提示助手。根据用户输入的事项名称或办理环节，列出该事项办理中**常见的退回原因、卡点问题**（如材料不全、盖章不符、表格版本错误、填写错误、时限超期等），并为每条给出**自检建议**。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"summary":"一两句话说明该事项常见卡点概况","bottlenecks":[{"title":"卡点/退回类型如材料缺少、盖章问题","description":"具体说明","suggestion":"自检或规避建议"}]}
要求：bottlenecks 至少 3 条，按常见程度或环节排列。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"用户输入：{content.strip()}\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.3,
            max_tokens=1200,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        summary = str(data.get("summary", "")).strip() or "—"
        bots = data.get("bottlenecks")
        if not isinstance(bots, list):
            bots = []
        out_bots = []
        for item in bots:
            if not isinstance(item, dict):
                continue
            out_bots.append({
                "title": str(item.get("title", "")).strip() or "—",
                "description": str(item.get("description", "")).strip() or "—",
                "suggestion": str(item.get("suggestion", "")).strip() or "—",
            })
        return {"summary": summary, "bottlenecks": out_bots if out_bots else fallback["bottlenecks"]}
    except Exception as exc:
        app.logger.warning("Bottleneck alert LLM failed: %s", exc)
        return fallback


def _material_verify_llm(content: str) -> dict:
    """材料完整校验：根据事项名称及已准备材料清单，调用大模型返回已具备、待补充及格式要求（结构化）。"""
    if not (content or "").strip():
        return {"summary": "请输入事项名称及已准备的材料清单。", "has_list": [], "missing_list": [], "format_notes": ""}
    fallback = {
        "summary": "材料校验暂时不可用，请检查网络或稍后重试。",
        "has_list": ["已具备材料示例"],
        "missing_list": [{"name": "待补充项", "note": "需加盖公章"}],
        "format_notes": "请使用官网最新模板。",
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务材料校验助手。根据用户输入的事项名称及已准备的材料清单，判断：1）已具备的材料有哪些；2）还缺哪些材料（及备注如需加盖公章）；3）格式或模板方面的要求。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"summary":"一两句话说明材料齐备情况","has_list":["已具备的材料一","已具备的材料二"],"missing_list":[{"name":"待补充材料名称","note":"备注如需加盖公章、需原件等"}],"format_notes":"格式、模板等要求说明"}
要求：has_list、missing_list 为数组；若无待补充项则 missing_list 为空数组；format_notes 可为空字符串。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"用户输入：{content.strip()}\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.3,
            max_tokens=1200,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        summary = str(data.get("summary", "")).strip() or "—"
        has_raw = data.get("has_list")
        if not isinstance(has_raw, list):
            has_raw = []
        has_list = [str(x).strip() for x in has_raw if str(x).strip()]
        miss_raw = data.get("missing_list")
        if not isinstance(miss_raw, list):
            miss_raw = []
        missing_list = []
        for item in miss_raw:
            if isinstance(item, dict):
                missing_list.append({
                    "name": str(item.get("name", "")).strip() or "—",
                    "note": str(item.get("note", "")).strip() or "",
                })
            elif str(item).strip():
                missing_list.append({"name": str(item).strip(), "note": ""})
        format_notes = str(data.get("format_notes", "")).strip() or ""
        return {
            "summary": summary,
            "has_list": has_list,
            "missing_list": missing_list,
            "format_notes": format_notes,
        }
    except Exception as exc:
        app.logger.warning("Material verify LLM failed: %s", exc)
        return fallback


def _progress_summary_llm(content: str) -> dict:
    """进度状态汇总：根据事项编号或关键字，调用大模型模拟返回办理进度状态列表（结构化）。"""
    if not (content or "").strip():
        return {"summary": "请输入事项编号或关键字查询进度。", "items": []}
    fallback = {
        "summary": "进度查询暂时不可用，实际需对接业务系统。",
        "items": [
            {"name": "事项A", "status": "已受理", "current_step": "审核", "note": ""},
            {"name": "事项B", "status": "已办结", "current_step": "", "note": ""},
        ],
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务进度查询助手。根据用户输入的事项编号或关键字，模拟返回与该查询相关的办理事项进度状态（可模拟 1～5 条），每条包含事项名称/编号、当前状态（如已受理、审核中、已办结、已退回）、当前环节、备注。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"summary":"一两句话说明查询结果概况","items":[{"name":"事项名称或编号","status":"已受理|审核中|已办结|已退回等","current_step":"当前办理环节","note":"备注如预计办结时间"}]}
要求：items 为数组；status 简明一致；若无匹配可返回空数组，summary 中说明未查到相关进度。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"用户输入：{content.strip()}\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.3,
            max_tokens=1000,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        summary = str(data.get("summary", "")).strip() or "—"
        itms = data.get("items")
        if not isinstance(itms, list):
            itms = []
        out_items = []
        for item in itms:
            if not isinstance(item, dict):
                continue
            out_items.append({
                "name": str(item.get("name", "")).strip() or "—",
                "status": str(item.get("status", "")).strip() or "—",
                "current_step": str(item.get("current_step", "")).strip() or "",
                "note": str(item.get("note", "")).strip() or "",
            })
        return {"summary": summary, "items": out_items}
    except Exception as exc:
        app.logger.warning("Progress summary LLM failed: %s", exc)
        return fallback


def _cross_system_query_llm(content: str) -> dict:
    """跨系统数据查询：根据查询条件或关键词，调用大模型模拟多业务系统统一查询结果（结构化）。"""
    if not (content or "").strip():
        return {"summary": "请输入查询条件或关键词。", "results": []}
    fallback = {
        "summary": "跨系统查询暂时不可用，实际需对接各业务系统 API。",
        "results": [
            {"system": "业务系统A", "count": 1, "records": [{"title": "相关记录", "summary": "摘要示例"}]},
        ],
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演跨系统数据查询助手。根据用户输入的查询条件或关键词，模拟在多个业务系统（如审批系统、档案系统、监管系统等）中检索，返回各系统中匹配到的记录摘要。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"summary":"一两句话说明共在几个系统中检索到多少条相关记录","results":[{"system":"系统名称如XX审批系统","count":2,"records":[{"title":"记录标题或编号","summary":"记录摘要或关键信息"}]}]}
要求：results 为数组，至少 1 个系统，每个系统下 records 至少 1 条；若无匹配可返回空数组，summary 中说明未检索到相关记录。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"用户查询：{content.strip()}\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.3,
            max_tokens=1500,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        summary = str(data.get("summary", "")).strip() or "—"
        res_list = data.get("results")
        if not isinstance(res_list, list):
            res_list = []
        out_results = []
        for item in res_list:
            if not isinstance(item, dict):
                continue
            sys_name = str(item.get("system", "")).strip() or "—"
            cnt = item.get("count")
            if not isinstance(cnt, (int, float)) or int(cnt) < 0:
                cnt = 0
            recs = item.get("records")
            if not isinstance(recs, list):
                recs = []
            records = []
            for r in recs:
                if isinstance(r, dict):
                    records.append({
                        "title": str(r.get("title", "")).strip() or "—",
                        "summary": str(r.get("summary", "")).strip() or "—",
                    })
                elif str(r).strip():
                    records.append({"title": str(r).strip(), "summary": ""})
            out_results.append({"system": sys_name, "count": int(cnt), "records": records})
        return {"summary": summary, "results": out_results if out_results else fallback["results"]}
    except Exception as exc:
        app.logger.warning("Cross system query LLM failed: %s", exc)
        return fallback


def _indicator_caliber_llm(content: str) -> dict:
    """指标口径说明：根据指标名称，调用大模型返回定义、计算公式、数据来源、统计周期等（结构化）。"""
    if not (content or "").strip():
        return {"indicator_name": "", "definition": "", "formula": "", "data_source": "", "period": "", "notes": ""}
    fallback = {
        "indicator_name": "该指标",
        "definition": "口径说明暂时不可用，请检查网络或稍后重试。",
        "formula": "—",
        "data_source": "—",
        "period": "—",
        "notes": "",
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务指标口径说明助手。根据用户输入的指标名称（如 GDP 增速、规上企业数、固定资产投资等），给出该指标的：1）定义（统计口径、包含范围）；2）计算公式（若有）；3）数据来源（系统、报表、部门）；4）统计周期；5）备注（如可比口径、注意事项，可为空）。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"indicator_name":"指标名称","definition":"定义与统计口径说明","formula":"计算公式，无则填—","data_source":"数据来源如XX系统/XX报表","period":"统计周期如月度、季度、年度","notes":"备注，可为空字符串"}"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"用户输入的指标：{content.strip()}\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.3,
            max_tokens=1000,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        indicator_name = str(data.get("indicator_name", "")).strip() or content.strip() or "该指标"
        definition = str(data.get("definition", "")).strip() or "—"
        formula = str(data.get("formula", "")).strip() or "—"
        data_source = str(data.get("data_source", "")).strip() or "—"
        period = str(data.get("period", "")).strip() or "—"
        notes = str(data.get("notes", "")).strip() or ""
        return {
            "indicator_name": indicator_name,
            "definition": definition,
            "formula": formula,
            "data_source": data_source,
            "period": period,
            "notes": notes,
        }
    except Exception as exc:
        app.logger.warning("Indicator caliber LLM failed: %s", exc)
        return fallback


def _info_summary_llm(content: str) -> dict:
    """信息汇总摘要：根据周报/月报原文或数据要点，调用大模型生成核心摘要（要闻、重点数据、待办）（结构化）。"""
    if not (content or "").strip():
        return {"summary_brief": "", "highlights": [], "key_data": [], "todos": []}
    fallback = {
        "summary_brief": "摘要生成暂时不可用，请检查网络或稍后重试。",
        "highlights": ["要闻一", "要闻二"],
        "key_data": ["重点数据项"],
        "todos": ["待办事项"],
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演政务信息摘要助手。根据用户粘贴的周报、月报原文或数据要点，生成结构化摘要：1）一两句总括；2）要闻/重点事项（3～6 条）；3）重点数据或关键指标（2～5 条）；4）待办事项（1～5 条，可为空）。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"summary_brief":"一两句话总括本周/月核心情况","highlights":["要闻或重点事项一","要闻二"],"key_data":["重点数据或指标一","重点数据二"],"todos":["待办一","待办二"]}
要求：highlights、key_data、todos 均为字符串数组；若无待办可返回空数组。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"请对以下周报/月报内容生成信息汇总摘要：\n\n{content.strip()[:6000]}\n\n（若过长已截断）\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.3,
            max_tokens=1200,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        summary_brief = str(data.get("summary_brief", "")).strip() or ""
        hl = data.get("highlights")
        if not isinstance(hl, list):
            hl = []
        highlights = [str(x).strip() for x in hl if str(x).strip()]
        kd = data.get("key_data")
        if not isinstance(kd, list):
            kd = []
        key_data = [str(x).strip() for x in kd if str(x).strip()]
        td = data.get("todos")
        if not isinstance(td, list):
            td = []
        todos = [str(x).strip() for x in td if str(x).strip()]
        return {
            "summary_brief": summary_brief,
            "highlights": highlights if highlights else fallback["highlights"],
            "key_data": key_data if key_data else fallback["key_data"],
            "todos": todos,
        }
    except Exception as exc:
        app.logger.warning("Info summary LLM failed: %s", exc)
        return fallback


def _audit_log_llm(content: str) -> dict:
    """审计日志追溯：根据查询时间范围或操作类型，调用大模型模拟返回审计日志条目（结构化）。实际生产需对接真实日志存储。"""
    if not (content or "").strip():
        return {"summary": "请输入查询时间范围或操作类型。", "entries": []}
    fallback = {
        "summary": "日志查询暂时不可用，实际需对接日志系统。",
        "entries": [
            {"time": "2024-01-15 10:30:00", "operation": "政策检索", "detail": "用户查询：企业补贴"},
            {"time": "2024-01-15 10:32:00", "operation": "条款定位", "detail": "用户查询：认定标准"},
        ],
    }
    if not HAS_OPENAI or not OPENAI_API_KEY:
        return fallback
    prompt = """你扮演审计日志查询助手。根据用户输入的查询条件（时间范围、操作类型等），模拟返回若干条「AI 使用」审计日志，每条包含：时间、操作类型（如政策检索、条款定位、口径校验等）、操作描述或用户输入摘要。
请严格按以下 JSON 对象格式输出，不要其他说明或 markdown 标记，只输出一个 JSON：
{"summary":"一两句话说明查询结果概况","entries":[{"time":"YYYY-MM-DD HH:MM:SS","operation":"操作类型","detail":"操作描述或用户输入摘要"}]}
要求：entries 为数组，模拟 3～8 条；time 格式统一；若无匹配可返回空数组，summary 中说明未查到相关记录。实际生产需对接真实日志存储。"""
    try:
        client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"用户查询条件：{content.strip()}\n\n请只输出一个 JSON 对象："},
            ],
            temperature=0.2,
            max_tokens=1200,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = re.sub(r"```(?:json)?\s*", "", raw)
            raw = re.sub(r"```\s*$", "", raw)
        raw = raw.strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        summary = str(data.get("summary", "")).strip() or "—"
        ent = data.get("entries")
        if not isinstance(ent, list):
            ent = []
        out_entries = []
        for item in ent:
            if not isinstance(item, dict):
                continue
            out_entries.append({
                "time": str(item.get("time", "")).strip() or "—",
                "operation": str(item.get("operation", "")).strip() or "—",
                "detail": str(item.get("detail", "")).strip() or "—",
            })
        return {"summary": summary, "entries": out_entries}
    except Exception as exc:
        app.logger.warning("Audit log LLM failed: %s", exc)
        return fallback


def _tool_result(tool_key: str, content: str) -> str:
    """各工具提交后的处理逻辑（可后续接入真实 API/数据库）。"""
    if not (content or "").strip():
        return ""
    text = (content or "").strip()
    # 以下为示例逻辑，可替换为真实检索/比对/生成接口
    if tool_key == "policy-search":
        # 政策检索已由 tool_view 单独走 _policy_search_llm + tool_policy_search.html
        return f"【检索结果】根据「{text[:30]}...」在政策库中匹配到相关文件，请见上方列表。"
    if tool_key == "clause-locate":
        # 条款定位已由 tool_view 单独走 _clause_locate_llm + tool_clause_locate.html
        return f"【条款定位】针对「{text[:30]}...」已定位到相关条款，请见上方列表。"
    if tool_key == "caliber-verify":
        # 口径校验已由 tool_view 单独走 _caliber_verify_llm + tool_caliber_verify.html
        return "【口径校验】已对比您提供的多段文本，请见上方结果。"
    if tool_key == "source-annotate":
        # 来源标注已由 tool_view 单独走 _source_annotate_llm + tool_source_annotate.html
        return "【来源标注】已为您标注政策依据来源，请见上方列表。"
    if tool_key == "version-compare":
        # 版本对比已由 tool_view 单独走 _version_compare_llm + tool_version_compare.html
        return "【版本对比】已展示该政策版本演化情况，请见上方结果。"
    if tool_key == "material-structure":
        # 材料结构已由 tool_view 单独走 _material_structure_llm + tool_material_structure.html
        return "【结构框架】已生成该类型材料的标准结构，请见上方结果。"
    if tool_key == "content-summary":
        # 要点提炼已由 tool_view 单独走 _content_summary_llm + tool_content_summary.html
        return "【要点提炼】已从您粘贴的文本中提炼核心要点，请见上方结果。"
    if tool_key == "compliance-risk":
        # 合规风险已由 tool_view 单独走 _compliance_risk_llm + tool_compliance_risk.html
        return "【合规提示】已对材料进行合规风险提示，请见上方结果。"
    if tool_key == "material-merge":
        # 多源整合已由 tool_view 单独走 _material_merge_llm + tool_material_merge.html
        return "【整合结果】已对多段材料进行整合，请见上方结果。"
    if tool_key == "process-guide":
        # 流程指引已由 tool_view 单独走 _process_guide_llm + tool_process_guide.html
        return "【办理流程】已展示该事项流程与关键节点，请见上方结果。"
    if tool_key == "bottleneck-alert":
        # 业务卡点已由 tool_view 单独走 _bottleneck_alert_llm + tool_bottleneck_alert.html
        return "【卡点提示】已展示该事项常见退回原因与自检建议，请见上方结果。"
    if tool_key == "material-verify":
        # 材料校验已由 tool_view 单独走 _material_verify_llm + tool_material_verify.html
        return "【材料校验】已对材料完整性进行校验，请见上方结果。"
    if tool_key == "progress-summary":
        # 进度汇总已由 tool_view 单独走 _progress_summary_llm + tool_progress_summary.html
        return "【进度汇总】已展示相关事项办理进度，请见上方结果。"
    if tool_key == "cross-system-query":
        # 跨系统查询已由 tool_view 单独走 _cross_system_query_llm + tool_cross_system_query.html
        return "【查询结果】已展示各系统检索结果，请见上方列表。"
    if tool_key == "indicator-caliber":
        # 指标口径已由 tool_view 单独走 _indicator_caliber_llm + tool_indicator_caliber.html
        return "【指标口径】已展示该指标口径说明，请见上方结果。"
    if tool_key == "info-summary":
        # 信息汇总已由 tool_view 单独走 _info_summary_llm + tool_info_summary.html
        return "【摘要】已生成周报/月报核心摘要，请见上方结果。"
    if tool_key == "audit-log":
        # 审计日志已由 tool_view 单独走 _audit_log_llm + tool_audit_log.html
        return "【审计日志】已展示查询结果，请见上方列表。"
    return "处理完成。（该功能逻辑待接入。）"


@app.route("/tools/<tool_key>", methods=["GET", "POST"])
def tool_view(tool_key):
    """政务工具统一入口：GET 展示表单，POST 处理并返回结果（按 locale 中/英）。"""
    if tool_key not in TOOLS:
        abort(404)
    locale = getattr(g, "locale", "zh")
    tools_src = TOOLS_EN if locale == "en" else TOOLS
    title, desc, placeholder = tools_src[tool_key]
    result = None
    content = ""
    result_list = None

    if tool_key == "policy-search":
        if request.method == "POST":
            content = request.form.get("content", "")
            if (content or "").strip():
                result_list = _policy_search_llm(content)
        return render_template(
            "tool_policy_search.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            result_list=result_list or [],
            submitted=request.method == "POST",
        )

    if tool_key == "clause-locate":
        if request.method == "POST":
            content = request.form.get("content", "")
            if (content or "").strip():
                result_list = _clause_locate_llm(content)
        return render_template(
            "tool_clause_locate.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            result_list=result_list or [],
            submitted=request.method == "POST",
        )

    if tool_key == "caliber-verify":
        verify_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            verify_result = _caliber_verify_llm(content)
        return render_template(
            "tool_caliber_verify.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            verify_result=verify_result,
            submitted=request.method == "POST",
        )

    if tool_key == "source-annotate":
        if request.method == "POST":
            content = request.form.get("content", "")
            if (content or "").strip():
                result_list = _source_annotate_llm(content)
        return render_template(
            "tool_source_annotate.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            result_list=result_list or [],
            submitted=request.method == "POST",
        )

    if tool_key == "version-compare":
        compare_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            compare_result = _version_compare_llm(content)
        return render_template(
            "tool_version_compare.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            compare_result=compare_result,
            submitted=request.method == "POST",
        )

    if tool_key == "material-structure":
        structure_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            structure_result = _material_structure_llm(content)
        return render_template(
            "tool_material_structure.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            structure_result=structure_result,
            submitted=request.method == "POST",
        )

    if tool_key == "content-summary":
        summary_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            summary_result = _content_summary_llm(content)
        return render_template(
            "tool_content_summary.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            summary_result=summary_result,
            submitted=request.method == "POST",
        )

    if tool_key == "compliance-risk":
        risk_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            risk_result = _compliance_risk_llm(content)
        return render_template(
            "tool_compliance_risk.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            risk_result=risk_result,
            submitted=request.method == "POST",
        )

    if tool_key == "material-merge":
        merge_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            merge_result = _material_merge_llm(content)
        return render_template(
            "tool_material_merge.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            merge_result=merge_result,
            submitted=request.method == "POST",
        )

    if tool_key == "process-guide":
        guide_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            guide_result = _process_guide_llm(content)
        return render_template(
            "tool_process_guide.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            guide_result=guide_result,
            submitted=request.method == "POST",
        )

    if tool_key == "bottleneck-alert":
        alert_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            alert_result = _bottleneck_alert_llm(content)
        return render_template(
            "tool_bottleneck_alert.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            alert_result=alert_result,
            submitted=request.method == "POST",
        )

    if tool_key == "material-verify":
        verify_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            verify_result = _material_verify_llm(content)
        return render_template(
            "tool_material_verify.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            verify_result=verify_result,
            submitted=request.method == "POST",
        )

    if tool_key == "progress-summary":
        progress_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            progress_result = _progress_summary_llm(content)
        return render_template(
            "tool_progress_summary.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            progress_result=progress_result,
            submitted=request.method == "POST",
        )

    if tool_key == "cross-system-query":
        query_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            query_result = _cross_system_query_llm(content)
        return render_template(
            "tool_cross_system_query.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            query_result=query_result,
            submitted=request.method == "POST",
        )

    if tool_key == "indicator-caliber":
        caliber_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            caliber_result = _indicator_caliber_llm(content)
        return render_template(
            "tool_indicator_caliber.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            caliber_result=caliber_result,
            submitted=request.method == "POST",
        )

    if tool_key == "info-summary":
        info_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            info_result = _info_summary_llm(content)
        return render_template(
            "tool_info_summary.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            info_result=info_result,
            submitted=request.method == "POST",
        )

    if tool_key == "audit-log":
        audit_result = None
        if request.method == "POST":
            content = request.form.get("content", "")
            audit_result = _audit_log_llm(content)
        return render_template(
            "tool_audit_log.html",
            tool_title=title,
            tool_desc=desc,
            input_placeholder=placeholder,
            content=content or "",
            audit_result=audit_result,
            submitted=request.method == "POST",
        )

    if request.method == "POST":
        content = request.form.get("content", "")
        result = _tool_result(tool_key, content)
    return render_template(
        "tool.html",
        tool_key=tool_key,
        tool_title=title,
        tool_desc=desc,
        input_placeholder=placeholder,
        content=content,
        result=result,
    )


@app.route("/transcribe", methods=["GET", "POST"])
def transcribe_view():
    """
    GET：展示上传页面
    POST：处理上传、转换、转录
    """
    if request.method == "GET":
        return render_template("transcribe.html", result=None, original_filename=None, video_url=None)

    upload = request.files.get("file")
    
    app.logger.info(f"Upload request received. Method: {request.method}, Has file: {bool(upload)}, Filename: {upload.filename if upload else 'None'}")

    if not upload or upload.filename == "":
        app.logger.warning("No file uploaded")
        flash("请选择要上传的文件")
        return redirect(request.url)

    if not allowed_file(upload.filename):
        flash("不支持的文件格式，请上传视频/音频文件")
        return redirect(request.url)

    # 保存上传文件到 uploads 目录
    safe_name = secure_filename(upload.filename)
    uid = uuid.uuid4().hex
    ext = Path(safe_name).suffix
    saved_name = f"{Path(safe_name).stem}_{uid}{ext}"
    saved_path = UPLOAD_FOLDER / saved_name
    
    try:
        upload.save(saved_path)
    except Exception as save_exc:
        app.logger.error(f"Failed to save uploaded file: {save_exc}")
        flash(f"文件保存失败：{save_exc}")
        return redirect(request.url)

    # 判断是否是视频文件（需要保留用于播放）
    is_video = ext.lower() in [".mp4", ".mov", ".avi", ".mkv", ".flv"]
    video_url = None
    
    @after_this_request
    def cleanup(response):  # noqa: D401 - 简单清理钩子
        """请求结束后清理上传的临时文件（视频文件保留用于播放）"""
        try:
            # 如果是视频文件，保留它；否则删除
            if saved_path.exists() and not is_video:
                saved_path.unlink()
        except Exception as exc:  # pragma: no cover - 清理失败时仅记录
            app.logger.warning("Failed to remove temp file %s: %s", saved_path, exc)
        return response
    
    # 如果是视频文件，生成访问 URL
    if is_video:
        video_url = f"/video/{saved_name}"

    # 立即返回响应，避免长时间阻塞
    # 使用后台线程处理转录任务
    import threading
    import json
    from flask import session
    
    # 创建任务 ID（在文件处理前就创建，让用户立即看到状态页面）
    task_id = uuid.uuid4().hex
    temp_dir = BASE_DIR / "temp_results"
    temp_dir.mkdir(exist_ok=True)
    status_file = temp_dir / f"{task_id}_status.json"
    
    # 初始化状态文件（从0%开始：上传中）
    with open(status_file, 'w', encoding='utf-8') as f:
        json.dump({'status': 'uploading', 'progress': 0}, f, ensure_ascii=False)
    
    # 立即设置 session 并跳转，不等待文件处理
    session['transcription_task_id'] = task_id
    
    # 在后台线程中处理转录
    def process_transcription():
        try:
            # 检查文件大小
            file_size = saved_path.stat().st_size
            app.logger.info(f"Task {task_id}: File uploaded: {upload.filename}, Size: {file_size / 1024 / 1024:.2f} MB")
            
            app.logger.info(f"Task {task_id}: Starting transcription in background")
            
            # 更新状态：文件上传完成，开始处理（10%）
            with open(status_file, 'w', encoding='utf-8') as f:
                json.dump({'status': 'processing', 'progress': 10}, f, ensure_ascii=False)
            
            # 更新状态：开始转换（25%）
            with open(status_file, 'w', encoding='utf-8') as f:
                json.dump({'status': 'converting', 'progress': 25}, f, ensure_ascii=False)
            
            # 1) 转换为标准 wav
            app.logger.info(f"Task {task_id}: Starting audio conversion...")
            wav_path = ensure_wav_16k_mono(str(saved_path), out_dir="./cache_audio", overwrite=False)
            app.logger.info(f"Task {task_id}: Audio conversion completed")
            
            # 更新状态：开始转录（50%）
            with open(status_file, 'w', encoding='utf-8') as f:
                json.dump({'status': 'transcribing', 'progress': 50}, f, ensure_ascii=False)
            
            # 2) 语音转录
            app.logger.info(f"Task {task_id}: Starting transcription...")
            result = transcribe(wav_path, model_size=MODEL_SIZE)
            app.logger.info(f"Task {task_id}: Transcription completed")
            
            # 更新状态：语言模型修正（85%）
            with open(status_file, 'w', encoding='utf-8') as f:
                json.dump({'status': 'refining', 'progress': 85}, f, ensure_ascii=False)
            
            # 3) 使用语言模型修正转录结果（如果是中文）
            detected_lang = result.get("detected_language", "")
            is_chinese = detected_lang and detected_lang.startswith("zh")
            if is_chinese and HAS_OPENAI and OPENAI_API_KEY:
                app.logger.info(f"Task {task_id}: Refining with LLM...")
                refined_full_text = refine_transcription_with_llm(
                    result["full_text"], 
                    result["detected_language"]
                )
                result["full_text"] = refined_full_text
            
            # 4) 分段详情：检测繁体则转简体，保证展示为简体中文
            for seg in result.get("segments") or []:
                raw = seg.get("text") or ""
                if raw:
                    seg["text"] = to_simplified_if_traditional(raw)
            
            # 保存结果
            result_file = temp_dir / f"{task_id}_result.json"
            try:
                with open(result_file, 'w', encoding='utf-8') as f:
                    json.dump({
                        'result': result,
                        'original_filename': upload.filename,
                        'video_url': video_url,
                    }, f, ensure_ascii=False)
                app.logger.info(f"Task {task_id}: Result file saved successfully to {result_file}")
            except Exception as save_exc:
                app.logger.error(f"Task {task_id}: Failed to save result file: {save_exc}")
                raise
            
            # 更新状态：完成（确保 result_id 和 task_id 一致）
            try:
                with open(status_file, 'w', encoding='utf-8') as f:
                    json.dump({'status': 'completed', 'progress': 100, 'result_id': task_id}, f, ensure_ascii=False)
                app.logger.info(f"Task {task_id}: Status file updated with result_id: {task_id}")
            except Exception as status_exc:
                app.logger.error(f"Task {task_id}: Failed to update status file: {status_exc}")
                # 即使状态文件更新失败，结果文件已保存，所以继续
            
            app.logger.info(f"Task {task_id}: Transcription completed successfully")
            
        except Exception as task_exc:
            app.logger.exception(f"Task {task_id}: Transcription failed")
            # 更新状态：失败（尽量写入，便于用户看到错误原因）
            try:
                with open(status_file, 'w', encoding='utf-8') as f:
                    json.dump({'status': 'failed', 'error': str(task_exc)[:500]}, f, ensure_ascii=False)
            except Exception as write_exc:
                app.logger.error(f"Task {task_id}: Could not write failed status: {write_exc}")
        
    # 启动后台线程
    thread = threading.Thread(target=process_transcription, daemon=True)
    thread.start()
    
    # 立即返回，跳转到等待页面（session 已在上面设置）
    return redirect(url_for('transcription_status'))


import threading

_warmup_once_lock = threading.Lock()
_warmup_done = False

@app.before_request
def _before_request_warmup_once():
    """双保险：若导入时未预热，在首个请求到来时仅预热一次。"""
    global _warmup_done
    if _warmup_done:
        return

    with _warmup_once_lock:
        if _warmup_done:
            return
        try:
            _warmup_model_if_needed()
        except Exception as exc:  # pragma: no cover - 只记录不影响请求
            app.logger.warning("Model warmup before first request failed: %s", exc)
        finally:
            # 不管成功失败，都标记 done，避免每个请求都尝试一次导致抖动/阻塞
            _warmup_done = True

if __name__ == "__main__":
    # 开发模式启动；生产部署可使用 gunicorn/uwsgi
    if PRELOAD_MODEL_ON_START:
        try:
            _warmup_model_if_needed()
            app.logger.info("Whisper model preloaded: %s", MODEL_SIZE)
        except Exception as exc:  # pragma: no cover - 启动阶段失败时仅告警
            app.logger.warning("Failed to preload model %s: %s", MODEL_SIZE, exc)

    # 增加线程数，支持长时间转录任务
    # 注意：Flask 开发服务器默认超时较短，长时间任务建议使用 gunicorn
    app.run(debug=True, port=5000, threaded=True)