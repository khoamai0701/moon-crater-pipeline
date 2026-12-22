FROM python:3.13-slim

# OpenCV (pulled in by ultralytics) needs these system libraries.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Packages first: this layer is rebuilt only when requirements.txt changes.
# The CPU build of PyTorch is far smaller than the default one.
COPY requirements.txt .
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

# Only what the worker needs. model.json says which model is live; without it the worker
# cannot import config.
COPY config.py detection.py detection_types.py live_model.py model.json ./
COPY scripts/worker.py scripts/

CMD ["python", "scripts/worker.py"]
