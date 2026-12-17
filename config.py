"""Settings shared by the detector, the workers and the evaluation."""

# Detections below this confidence are dropped. Chosen on the validation split
# (scripts/threshold_curve.py): F1 is flat from 0.25 to 0.40, and 0.30 gives about as
# many detections as labeled craters.
CONFIDENCE_CUTOFF = 0.30
