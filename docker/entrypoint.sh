#!/bin/sh
# 首次启动：生成登录密钥、建表、导入技能树和题目；以后启动只做升级
set -e
umask 077
mkdir -p /data/secrets
[ -s /data/secrets/auth.env ] || python -c "import secrets;print('JWT_SECRET='+secrets.token_hex(32))" > /data/secrets/auth.env
python -m pathpilot.content_io init /srv/content
exec uvicorn pathpilot.main:app --host 0.0.0.0 --port 8710 --no-server-header --proxy-headers --forwarded-allow-ips '*'
