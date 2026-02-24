#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试 OpenAI API 是否正常工作"""

import os
import sys

# 添加当前目录到路径
sys.path.insert(0, os.path.dirname(__file__))

try:
    import openai
except ImportError:
    print("错误：未安装 openai 库，请运行: pip install openai")
    sys.exit(1)

# 从环境变量读取，勿将密钥写入代码
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_MODEL = "gpt-4o-mini"

print("=" * 50)
print("OpenAI API 测试")
print("=" * 50)
print(f"OPENAI_API_KEY exists: {bool(OPENAI_API_KEY)}")
print(f"OPENAI_API_KEY length: {len(OPENAI_API_KEY) if OPENAI_API_KEY else 0}")
print(f"OPENAI_MODEL: {OPENAI_MODEL}")
print(f"OPENAI_BASE_URL: {OPENAI_BASE_URL}")
print()

# 测试文本（繁体中文）
test_text = "這是繁體中文測試，請幫我轉換成簡體中文。"
print(f"测试文本（繁体）: {test_text}")
print()

try:
    print("正在调用 OpenAI API...")
    client = openai.OpenAI(
        api_key=OPENAI_API_KEY,
        base_url=OPENAI_BASE_URL
    )
    
    prompt = f"这是我的语音转录结果，请帮我修正一下，并且使用简体中文\n\n{test_text}"
    
    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "user", "content": prompt}
        ],
        temperature=0.3,
        max_tokens=200,
    )
    
    result = response.choices[0].message.content.strip()
    print("✅ API 调用成功！")
    print(f"返回结果（简体）: {result}")
    print()
    
    # 检查是否真的转换了
    if "繁體" in test_text and "繁體" not in result:
        print("✅ 确认：繁体已转换为简体")
    else:
        print("⚠️  警告：可能没有正确转换")
        
except Exception as e:
    print(f"❌ API 调用失败: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
