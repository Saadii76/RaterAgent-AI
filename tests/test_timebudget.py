"""Synthetic deadline tests; no real task acquisition or submission."""
import pytest
from agent.timebudget import (
    Budget,parse_estimate,parse_countdown,REVIEW_RESERVE_SECONDS,
)


def test_estimated_task_time_is_not_a_hard_expiration():
    assert parse_estimate("12 - 15 minutes")==720
    assert parse_estimate("Average Estimated Time = 15 minutes")==900
    assert parse_estimate("nonsense")==720
    assert parse_countdown("04:59")==299
    assert parse_countdown("92:99") is None
    budget=Budget.start("12345","12 - 15 minutes",clock=100)
    assert budget.actual_expires_monotonic is None
    assert budget.remaining(clock=100)==720
    assert budget.evidence_seconds(clock=100)==570
    assert budget.can_start_expensive_step(clock=100)
    assert budget.status(clock=101)["hard_expiration_observed"] is False


def test_review_reserve_prevents_last_minute_model_work():
    budget=Budget.start("12345","12 minutes",clock=10)
    assert budget.can_start_expensive_step(clock=10+540)
    assert not budget.can_start_expensive_step(clock=10+545)
    assert budget.evidence_seconds(clock=10+580)==0
    assert budget.status(clock=10+580)["analysis_stopped"] is True


def test_real_visible_expiration_wins_over_estimate():
    budget=Budget.start("12345","12 - 15 minutes",clock=100)
    assert budget.update_actual_expiration("05:00",clock=120)
    assert budget.remaining(clock=120)==300
    assert budget.status(clock=120)["hard_expiration_observed"] is True
    assert budget.evidence_seconds(clock=120)==150
    assert not budget.update_actual_expiration("12:99",clock=121)
    assert budget.remaining(clock=140)==280
    assert budget.update_actual_expiration("02:00",clock=145)
    assert budget.remaining(clock=145)==120
    assert budget.actual_expires_monotonic==265


def test_warning_thresholds_report_each_stage_without_popup():
    budget=Budget.start("12345","12 minutes",clock=0)
    assert budget.warning(clock=200) is None
    assert budget.warning(clock=420)==300
    assert budget.warning(clock=440) is None
    assert budget.warning(clock=610)==120
    assert budget.warning(clock=670)==60
    assert budget.warning(clock=675) is None

def test_status_warning_badge_remains_visible_until_next_threshold():
    budget=Budget.start("12345","12 minutes",clock=0)
    assert budget.status(clock=419)["warning_seconds"] is None
    assert budget.status(clock=420)["warning_seconds"] == 300
    assert budget.status(clock=421)["warning_seconds"] == 300
    assert budget.status(clock=600)["warning_seconds"] == 120
    assert budget.status(clock=660)["warning_seconds"] == 60
