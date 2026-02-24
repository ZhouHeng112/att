#!/bin/bash
# 生成精简版压缩包（仅源码+模板+静态资源，不含 venv/uploads/cache 等）
# 压缩后约几 MB，能代表全部技术细节；解压后需 pip install -r requirements.txt 并创建空目录

set -e
cd "$(dirname "$0")"
OUT=att_slim_$(date +%Y%m%d).zip

zip -r "$OUT" . \
  -x "venv/*" \
  -x "uploads/*" \
  -x "cache_audio/*" \
  -x "temp_results/*" \
  -x "__pycache__/*" \
  -x "*.pyc" \
  -x ".git/*" \
  -x "*.mp4" \
  -x "*.mov" \
  -x "*.wav" \
  -x "make_slim_package.sh" \
  -x ".DS_Store"

echo "已生成: $OUT"
ls -lh "$OUT"
