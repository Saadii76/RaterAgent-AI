"""Monotonic task-time budgets; estimates are never misrepresented as expiry.

RaterHub's 'Average Estimated Time' is a planning target. The separate
task-expiration countdown, when visible, is a hard upper bound.
"""
from dataclasses import dataclass
import math
import re
import time
from datetime import datetime, timezone

DEFAULT_ESTIMATE_SECONDS=12*60
MIN_ESTIMATE_SECONDS=4*60
MAX_ESTIMATE_SECONDS=60*60
REVIEW_RESERVE_SECONDS=150
MIN_RUN_SECONDS=30
WARNING_THRESHOLDS=(300,120,60)


def parse_estimate(text):
    if not isinstance(text,str):
        return DEFAULT_ESTIMATE_SECONDS
    # "12 - 15 minutes": choose lower bound, never the upper bound.
    m=re.search(r"(\d{1,3})(?:\s*[-–]\s*(\d{1,3}))?\s*(?:minutes?|mins?)\b",text,re.I)
    if not m:
        return DEFAULT_ESTIMATE_SECONDS
    minutes=int(m.group(1))
    if not MIN_ESTIMATE_SECONDS//60<=minutes<=MAX_ESTIMATE_SECONDS//60:
        return DEFAULT_ESTIMATE_SECONDS
    return minutes*60


def parse_countdown(text):
    if not isinstance(text,str):
        return None
    m=re.fullmatch(r"\s*(\d{1,3}):(\d{2})\s*",text)
    if not m:
        return None
    minutes,seconds=map(int,m.groups())
    if seconds>=60 or minutes>120:
        return None
    return minutes*60+seconds


@dataclass
class Budget:
    task_id: str
    estimated_seconds: int
    captured_monotonic: float
    reserve_seconds: int=REVIEW_RESERVE_SECONDS
    actual_expires_monotonic: float|None=None
    last_warning_seconds: int|None=None

    @classmethod
    def start(cls,task_id,estimate,clock=None):
        now=time.monotonic() if clock is None else float(clock)
        return cls(task_id,parse_estimate(estimate),now)

    def update_actual_expiration(self,seconds,*,clock=None):
        # Only callers that observed the VISIBLE task-expiration countdown
        # may set this hard deadline; do not derive it from the estimate.
        now=time.monotonic() if clock is None else float(clock)
        parsed=parse_countdown(seconds)
        if parsed is None:
            return False
        candidate=now+parsed
        self.actual_expires_monotonic=(candidate if self.actual_expires_monotonic is None
             else min(self.actual_expires_monotonic,candidate))
        return True

    def remaining(self,*,clock=None):
        now=time.monotonic() if clock is None else float(clock)
        estimate_remaining=max(0.0,self.captured_monotonic+self.estimated_seconds-now)
        if self.actual_expires_monotonic is None:
            return estimate_remaining
        hard=max(0.0,self.actual_expires_monotonic-now)
        return min(estimate_remaining,hard)

    def evidence_seconds(self,*,clock=None):
        return max(0.0,self.remaining(clock=clock)-self.reserve_seconds)

    def can_start_expensive_step(self,*,clock=None):
        return self.evidence_seconds(clock=clock)>=MIN_RUN_SECONDS

    def warning(self,*,clock=None):
        remaining=self.remaining(clock=clock)
        for threshold in sorted(WARNING_THRESHOLDS):
            if remaining<=threshold and (self.last_warning_seconds is None
                                         or threshold<self.last_warning_seconds):
                self.last_warning_seconds=threshold
                return threshold
        return None

    def status(self,*,clock=None):
        remain=self.remaining(clock=clock)
        return {
          "estimated_minutes":self.estimated_seconds//60,
          "estimated_remaining_seconds":math.ceil(remain),
          "review_reserve_seconds":self.reserve_seconds,
          "evidence_remaining_seconds":math.floor(self.evidence_seconds(clock=clock)),
          "hard_expiration_observed":self.actual_expires_monotonic is not None,
          "analysis_stopped":not self.can_start_expensive_step(clock=clock),
          "warning_seconds":next((t for t in sorted(WARNING_THRESHOLDS) if remain<=t),None),
        }
