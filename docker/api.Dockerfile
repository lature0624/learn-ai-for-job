FROM python:3.12-slim
# ffmpeg：处理图片视频；poppler-utils：把 PDF 转成图片给评审看；libgl 等：读取 3D 文件；字体：生成分享图
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg poppler-utils fonts-noto-cjk libglu1-mesa libxcursor1 libxft2 libxinerama1 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/app/server
COPY app/server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/server .
COPY content /srv/content
COPY docker/entrypoint.sh /entrypoint.sh
RUN useradd -m transkill && mkdir -p /data /srv/app/media /srv/automation/state /srv/automation/log && chown -R transkill /data /srv/app/media /srv/automation && chmod 755 /entrypoint.sh
USER transkill
ENV PYTHONUNBUFFERED=1 PATHPILOT_SECRETS_DIR=/data/secrets
EXPOSE 8710
ENTRYPOINT ["/entrypoint.sh"]
