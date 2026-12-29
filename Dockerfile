FROM python:3.14-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: --retries 3 --timeout 100 -r requirements.txt && pip check
COPY model/bioclip2/ model/bioclip2/
COPY swagger/ swagger/
COPY samples/ samples/
COPY main.py test_api.py ./
ENV HOME=/tmp
RUN mkdir cache && chown 10001:10001 cache
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=25s --retries=3 CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/openapi.json',timeout=3).close()"]
CMD ["python","-m","uvicorn","main:app","--host","0.0.0.0","--port","8000"]
