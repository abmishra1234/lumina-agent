# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/data
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 fonts-dejavu-core curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv

FROM base AS deps
COPY backend/requirements.txt .
RUN pip install -r requirements.txt

# Local face models (likeness check, beauty landmarks) and person segmentation for Dream Scenes (OpenCV Zoo, Apache-2.0)
ENV FACE_MODELS_DIR=/srv/models
RUN mkdir -p /srv/models && cd /srv/models \
    && curl -fsSLo face_detection_yunet_2023mar.onnx \
       https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx \
    && curl -fsSLo face_recognition_sface_2021dec.onnx \
       https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx \
    && curl -fsSLo human_segmentation_pphumanseg_2023mar.onnx \
       https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/human_segmentation_pphumanseg/human_segmentation_pphumanseg_2023mar.onnx

FROM deps AS test
COPY backend/requirements-dev.txt .
RUN pip install pytest ruff
COPY .claude /srv/.claude
COPY backend /srv/backend
WORKDIR /srv/backend
RUN ruff check app tests && python -m pytest -q

FROM deps AS runtime
# Skills are shared by the router (manifest.yaml) and the Claude Agent SDK (SKILL.md)
COPY .claude /srv/.claude
COPY backend/app /srv/backend/app
WORKDIR /srv/backend
RUN useradd -r -u 10001 lumina && mkdir -p /data && chown lumina /data
USER lumina
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD curl -fsS http://localhost:8000/api/health || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers"]
