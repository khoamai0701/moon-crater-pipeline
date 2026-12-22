"""Settings shared by the detector, the workers and the evaluation."""
from live_model import load_live_model

# Detections below this confidence are dropped. It is read from model.json, the one place
# that says which model is live. It was chosen on the validation split
# (scripts/threshold_curve.py): F1 is flat from 0.25 to 0.40, and 0.30 gives about as
# many detections as labeled craters.
CONFIDENCE_CUTOFF = load_live_model().cutoff
