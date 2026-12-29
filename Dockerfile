FROM python:3.14-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN set -eu; \
    for index in https://pypi.tuna.tsinghua.edu.cn/simple/ https://mirrors.aliyun.com/pypi/simple/ https://pypi.org/simple/; do \
        echo "Installing dependencies from $index"; \
        if timeout 480s python -m pip install --index-url "$index" --disable-pip-version-check \
            --no-cache-dir --only-binary=:all: --retries 1 --timeout 30 -r requirements.txt; then \
            python -m pip check; \
            exit 0; \
        fi; \
        echo "Install failed or timed out for $index" >&2; \
    done; \
    exit 1
ENV HF_HUB_OFFLINE=1
COPY model/local_vit/ model/local_vit/
COPY swagger/ swagger/
COPY samples/ samples/
COPY main.py test_api.py names_zh.json ./
ENV HOME=/tmp
RUN mkdir cache && chown 10001:10001 cache
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=25s --retries=3 CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/openapi.json',timeout=3).close()"]
CMD ["python","-m","uvicorn","main:app","--host","0.0.0.0","--port","8000"]
