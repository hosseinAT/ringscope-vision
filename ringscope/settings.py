import os
from pathlib import Path

import cv2
import torch

HOME = Path(os.environ.get("RINGSCOPE_HOME", "runtime"))
SIZE = 128
RADIUS = 54
WEIGHTS = HOME / "vit.safetensors"
ARTIFACT = HOME / "detector.safetensors"
THREADS = int(os.getenv("RINGSCOPE_THREADS", "3"))
torch.set_num_threads(max(1, min(THREADS, 8)))
cv2.setNumThreads(1)
