"""Registered planner periods. Service and native grid widths are invariant."""
import os

PERIOD_MS = int(os.environ.get("P44_PERIOD_MS", "50"))
if PERIOD_MS not in (40, 50):
    raise ValueError("unregistered MPC period")
H = PERIOD_MS / 1000
DT = 0.005
FEEDBACK_TICKS = PERIOD_MS // 5
