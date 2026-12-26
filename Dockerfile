FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=3 RINGSCOPE_THREADS=3
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libstdc++6 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt && pip check
COPY ringscope ./ringscope
COPY benchmarks ./benchmarks
RUN mkdir -p runtime && chown -R 10001:10001 runtime
USER 10001:10001
RUN python -m ringscope prepare
EXPOSE 8040
ENTRYPOINT ["python","-m","ringscope"]
CMD ["serve","--host","0.0.0.0"]
