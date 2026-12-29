"""Local video preparation, rally suggestions, reels and court calibration."""

import os

# ONNX Runtime reports usage to Microsoft unless this is set before it loads.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
