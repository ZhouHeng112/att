import os
import sys
# sys 用来读取命令行参数，例如：python att.py input.wav

from faster_whisper import WhisperModel
# WhisperModel 是 faster-whisper 提供的本地语音识别模型封装（不依赖 OpenAI API）
# 它会在首次运行时下载模型到本机缓存目录，之后复用。

try:
    import zhconv
    HAS_ZHCONV = True
except ImportError:
    HAS_ZHCONV = False
    # 如果没有安装 zhconv，会跳过繁简转换


# =========================
# 设计目标（为了未来封装）
# =========================
# 1) transcribe() 作为“功能层”被产品调用：输入音频路径 -> 返回结构化结果
# 2) 模型只初始化一次：避免每次调用 transcribe() 都重新加载模型（性能/成本关键）
# 3) __main__ 仅用于你本地测试，不影响未来被 import 使用


# =========================
# 全局模型缓存（关键）
# =========================
# _MODEL 用来缓存 WhisperModel 实例：
# - 第一次调用 transcribe() 时初始化
# - 后续所有 transcribe() 复用同一个模型实例
_MODEL = None  # type: WhisperModel | None


def _get_model(model_size: str = "small") -> WhisperModel:
    """
    获取（或创建）全局 WhisperModel 实例
    这样做的原因：
    - WhisperModel 初始化会加载模型文件（耗时、占内存）
    - 如果每次 transcribe() 都 new 一个模型，会非常慢，也会浪费资源
    """
    global _MODEL

    # 如果模型已存在，直接返回（复用）
    if _MODEL is not None:
        return _MODEL

    # 否则初始化一个模型并缓存起来
    # device: "cpu" 或 "cuda"（有 NVIDIA 显卡时设 WHISPER_DEVICE=cuda 可大幅加速）
    # cpu_threads: 0=自动，或设 WHISPER_CPU_THREADS=8 等，多核可加速
    # compute_type="int8"：量化推理，速度/内存更友好
    device = os.environ.get("WHISPER_DEVICE", "cpu")
    compute_type = os.environ.get("WHISPER_COMPUTE_TYPE", "int8")
    cpu_threads = int(os.environ.get("WHISPER_CPU_THREADS", "0"))
    _MODEL = WhisperModel(
        model_size,
        device=device,
        compute_type=compute_type,
        cpu_threads=cpu_threads,
    )
    return _MODEL


def preload_model(model_size: str = "small") -> WhisperModel:
    """
    主动预加载模型，避免首个请求时才下载/初始化。
    部署服务时可在启动阶段调用一次。
    """
    return _get_model(model_size)


def transcribe(audio_path: str, model_size: str = "small", **kwargs) -> dict:
    """
    核心转写函数（功能层）
    :param audio_path: 音频文件路径（wav/mp3/m4a等）
    :param model_size: Whisper 模型大小（tiny/base/small/medium/large）
                       注意：首次初始化后会缓存模型。如果你传不同 model_size，
                       仍会复用第一次的模型（这是有意设计，保证稳定与性能）。
    :param kwargs: 可选，传给 model.transcribe()，如 beam_size、best_of、batch_size 等以调节速度/精度
    :return: dict，包含 detected_language, full_text, segments
    """
    # 准确率/速度权衡：beam_size、best_of 越大越准但越慢（默认 5；要加速可设 WHISPER_BEAM_SIZE=1）
    beam_size = int(os.environ.get("WHISPER_BEAM_SIZE", "5"))
    best_of = int(os.environ.get("WHISPER_BEST_OF", "5"))
    # 可选：提示词可提升专有名词/领域词汇准确率，如 WHISPER_INITIAL_PROMPT="会议 纪要 项目名称"
    initial_prompt = os.environ.get("WHISPER_INITIAL_PROMPT", "").strip() or None

    # 获取全局缓存模型（只会初始化一次）
    model = _get_model(model_size)

    # 执行语音转写
    transcribe_kw: dict = dict(
        beam_size=beam_size,
        best_of=best_of,
        **kwargs,
    )
    if initial_prompt:
        transcribe_kw["initial_prompt"] = initial_prompt
    segments, info = model.transcribe(audio_path, **transcribe_kw)

    # 用于拼接全文（后面用 join 合并）
    full_text_parts = []

    # 用于保存结构化分段结果（时间戳+文本）
    results = []

    # 遍历每一个识别片段
    for seg in segments:
        # seg.start：开始时间（秒）
        # seg.end：结束时间（秒）
        # seg.text：该时间段识别出的文本

        # 收集全文片段
        full_text_parts.append(seg.text)

        # 收集结构化结果
        results.append({
            "start": round(seg.start, 2),  # 起始时间，保留2位小数
            "end": round(seg.end, 2),      # 结束时间
            "text": seg.text               # 文本内容
        })

    # 拼接全文：这里用 "" 连接，最小实现；未来可改成 " ".join 或按段落换行
    full_text = "".join(full_text_parts)

    # 如果是中文（含 zh / zh-TW / zh-HK 等），转换为简体中文
    if HAS_ZHCONV and info.language and str(info.language).startswith('zh'):
        # 转换全文
        full_text = zhconv.convert(full_text, 'zh-cn')
        # 转换每个分段（分段详情展示用）
        for seg in results:
            seg['text'] = zhconv.convert(seg['text'], 'zh-cn')

    # 返回统一数据结构（这是未来产品的“标准输出”）
    return {
        "detected_language": info.language,
        "full_text": full_text,
        "segments": results
    }


# =========================
# CLI 测试入口（仅用于你本地测试）
# =========================
if __name__ == "__main__":
    # 如果用户没有传入音频路径，则提示正确用法并退出
    if len(sys.argv) < 2:
        print("Usage: python att.py input.wav")
        sys.exit(1)

    # 命令行输入的音频路径
    audio_file = sys.argv[1]

    # 调用功能层 transcribe()
    result = transcribe(audio_file)

    # 打印识别语言
    print("Detected language:", result["detected_language"])

    # 打印全文（最小版本：只打印全文）
    print("\nFull text:\n")
    print(result["full_text"])