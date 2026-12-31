FROM python:3.12-slim
ARG ZM_BUILD=local
ENV ZM_BUILD=${ZM_BUILD} PYTHONUNBUFFERED=1 JD_ROOT=/data JD_CONFIG=/config ZM_ENGINE=/app/engine/jd_update.py
RUN apt-get update && apt-get install -y --no-install-recommends mame-tools tzdata ca-certificates tini \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY app/requirements.txt /tmp/req.txt
RUN pip install --no-cache-dir -r /tmp/req.txt
COPY VERSION CHANGELOG.md /app/
COPY app /app/app
COPY web /app/web
COPY engine /app/engine
COPY updater /app/updater
COPY zm /usr/local/bin/zm
RUN chmod +x /usr/local/bin/zm && ln -s /usr/local/bin/zm /usr/local/bin/jd
WORKDIR /app/app
EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8787/api/version')"
ENTRYPOINT ["tini","--"]
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8787"]
