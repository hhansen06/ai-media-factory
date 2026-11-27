ARG BASE_IMAGE=nvcr.io/nvidia/pytorch:25.10-py3
FROM ${BASE_IMAGE}
ARG INSTALL_GPU_DEPS=1
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app PIP_NO_CACHE_DIR=1 DEBIAN_FRONTEND=noninteractive
WORKDIR /app

# espeak-ng (Kokoro-Phonemizer) + ffmpeg nur im GPU-Image
RUN if [ "$INSTALL_GPU_DEPS" = "1" ]; then \
      apt-get update && apt-get install -y --no-install-recommends espeak-ng ffmpeg libsndfile1 \
      && rm -rf /var/lib/apt/lists/*; \
    fi

COPY worker/requirements.txt worker/requirements-gpu.txt ./
# torch/torchvision stammen aus dem NGC-Image und werden NICHT ueberschrieben.
RUN pip install -r requirements.txt \
 && if [ "$INSTALL_GPU_DEPS" = "1" ]; then pip install -r requirements-gpu.txt; fi

COPY common ./common
COPY worker ./worker
CMD ["arq", "worker.worker.WorkerSettings"]
