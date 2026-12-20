# 用途：M11-4 考試網關 v0（2026-12-06，參考 Muse 自建）。
#   adapters：模型適配層（OpenAI 兼容上游：DeepSeek、百煉 Qwen；預留 OpenAI／Gemini／Claude，配密鑰即啟用）
#   core    ：考試會話臨時令牌（限時、限額、單會話不並發）、隨機挑戰碼、請求日誌、清理
#   api     ：FastAPI 路由（用戶端發放／查看／撤銷；/api/gw/v1/models、/api/gw/v1/chat/completions）
