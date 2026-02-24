#!/bin/bash
# 启动政务智能辅助平台 Web 服务（使用项目 venv）

cd "$(dirname "$0")"
source venv/bin/activate
python app.py
