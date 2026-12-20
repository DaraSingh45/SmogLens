# Local / container API (uvicorn)
FROM python:3.12-slim
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt requirements-depth.txt ./
ARG WITH_DEPTH=0
RUN pip install --no-cache-dir -r requirements.txt && if [ "$WITH_DEPTH" = "1" ]; then pip install --no-cache-dir -r requirements-depth.txt; fi
COPY app ./app
COPY models ./models
COPY scripts ./scripts
RUN if [ "$WITH_DEPTH" = "1" ]; then python scripts/download_depth_model.py; fi
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
