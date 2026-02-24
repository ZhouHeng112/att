from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional


class FFMpegNotFoundError(RuntimeError):
    """系统找不到 ffmpeg 可执行文件时抛出"""


class MediaProcessError(RuntimeError):
    """ffmpeg 转换失败时抛出，包含 stderr 信息"""


def _require_ffmpeg() -> str:
    """
    找到 ffmpeg 命令（跨平台）
    - 找不到则抛异常，方便上层产品提示用户安装
    """
    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        raise FFMpegNotFoundError(
            "ffmpeg not found. Please install ffmpeg and ensure it is in PATH."
        )
    return ffmpeg_path


def _hash_path_and_mtime(input_path: Path) -> str:
    """
    生成一个稳定的缓存key，用于“同一个文件不重复转换”
    这里用：绝对路径 + 修改时间 + 文件大小 来生成 hash
    """
    stat = input_path.stat()
    raw = f"{input_path.resolve()}|{stat.st_mtime_ns}|{stat.st_size}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def ensure_wav_16k_mono(
    input_path: str,
    out_dir: str = "./cache_audio",
    overwrite: bool = False,
) -> str:
    """
    将任意音频/视频文件转换成标准 wav（16kHz、单声道、PCM s16le）
    - 输入：mp4/mov/mp3/m4a/wav/... 都可以
    - 输出：wav 文件路径（字符串）

    这是一个“功能层”：
    - 不关心你的上层是谁（CLI/Web/队列）
    - 只负责把输入规范化成 ASR 友好的音频格式
    """
    ffmpeg = _require_ffmpeg()

    in_path = Path(input_path)
    if not in_path.exists():
        raise FileNotFoundError(f"Input file not found: {in_path}")

    out_dir_path = Path(out_dir)
    out_dir_path.mkdir(parents=True, exist_ok=True)

    # 使用缓存key避免重复转换
    key = _hash_path_and_mtime(in_path)
    out_wav = out_dir_path / f"{in_path.stem}_{key}.wav"

    # 如果已存在且不覆盖，则直接复用
    if out_wav.exists() and not overwrite:
        return str(out_wav)

    # ffmpeg 参数说明：
    # -vn            : 不要视频流（只取音频）
    # -ac 1          : 单声道
    # -ar 16000      : 16kHz 采样率（Whisper/ASR 常用）
    # -c:a pcm_s16le : PCM 16bit little-endian（标准 wav 编码）
    # -y             : 覆盖输出
    cmd = [
        ffmpeg,
        "-i", str(in_path),
        "-vn",
        "-ac", "1",
        "-ar", "16000",
        "-c:a", "pcm_s16le",
        "-y",
        str(out_wav),
    ]

    # 执行 ffmpeg
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    if proc.returncode != 0:
        # 把 stderr 打出来，方便定位格式/编码问题
        raise MediaProcessError(
            "ffmpeg failed.\n"
            f"Command: {' '.join(cmd)}\n"
            f"stderr:\n{proc.stderr}"
        )

    return str(out_wav)


if __name__ == "__main__":
    # 仅用于你本地测试：python media_audio.py input.mp4
    import sys

    if len(sys.argv) < 2:
        print("Usage: python media_audio.py input.mp4")
        raise SystemExit(1)

    out = ensure_wav_16k_mono(sys.argv[1])
    print("Generated wav:", out)