#!/usr/bin/env python3
"""Login configuration — secrets from environment, with backward compatibility

加载优先级:
  1. .env 文件 (通过 python-dotenv 自动加载)
  2. 环境变量 (UPS_SECRET_KEY, UPS_PASSWORD_HASH)
  3. 向后兼容: 旧版 APP_PASSWORD 硬编码密码
"""
import os
import secrets
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

# 自动加载 .env 文件（如果存在）
load_dotenv()

# ==================== SECRET KEY ====================
# 从环境变量读取固定 SECRET_KEY，避免每次重启导致 Flask session 失效
SECRET_KEY = os.environ.get('UPS_SECRET_KEY')
if SECRET_KEY is None:
    SECRET_KEY = secrets.token_hex(32)
    print("[警告] 环境变量 UPS_SECRET_KEY 未设置，已生成临时 SECRET_KEY（重启后 session 将失效）")
    print("[提示] 请将以下内容加入 .env 文件以固定 SECRET_KEY：")
    print(f"       UPS_SECRET_KEY={SECRET_KEY}")

# ==================== 密码哈希 ====================
# 优先从环境变量读取已生成的密码哈希
UPS_PASSWORD_HASH = os.environ.get('UPS_PASSWORD_HASH')

if UPS_PASSWORD_HASH is None:
    # 向后兼容：旧版 APP_PASSWORD 硬编码密码 → 生成哈希
    APP_PASSWORD = "855846"
    UPS_PASSWORD_HASH = generate_password_hash(APP_PASSWORD)
    print("[警告] 环境变量 UPS_PASSWORD_HASH 未设置，已从默认 APP_PASSWORD 生成临时哈希")
    print("[提示] 请将以下内容加入 .env 文件以固定密码：")
    print(f"       UPS_PASSWORD_HASH={UPS_PASSWORD_HASH}")
