"""Unit tests for the pure calculation engine of Husets Servicebog."""

from datetime import UTC, datetime, timedelta

from custom_components.hus_servicebog.const import (
    METRIC_CYCLES,
    METRIC_DAYS,
    METRIC_RUNTIME_HOURS,
    STATUS_DUE,
    STATUS_OK,
    STATUS_OVERDUE,
    STATUS_SOON,
)
from custom_components.hus_servicebog.engine import (
    TaskConfig,
    TaskRuntimeState,
    evaluate_task,
    is_state_active,
    slugify_task_id,
    summarize_tasks,
)


def test_slugify_task_id_danish_and_uniqueness():
    assert slugify_task_id("Røgalarm-test (1. sal)") == "roegalarm_test_1_sal"
    assert slugify_task_id("Årlig kalkfilter") == "aarlig_kalkfilter"
    existing = {"ventilationsfilter", "ventilationsfilter_2"}
    assert slugify_task_id("Ventilationsfilter", existing) == "ventilationsfilter_3"


def test_is_state_active_variants():
    assert is_state_active("on") is True
    assert is_state_active("cleaning") is True
    assert is_state_active("heating") is True
    assert is_state_active("off") is False
    assert is_state_active("idle") is False
    assert is_state_active("docked") is False
    assert is_state_active("unavailable") is False
    assert is_state_active("unknown") is False
    assert is_state_active(None) is False
    # Climate entity respects hvac_action
    assert is_state_active("heat", {"hvac_action": "idle"}) is False
    assert is_state_active("heat", {"hvac_action": "heating"}) is True


def test_evaluate_days_lifecycle_and_snooze():
    base = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    cfg = TaskConfig(task_id="filter", name="Filter", metric_type=METRIC_DAYS, target=100)
    rt = TaskRuntimeState(last_completed=base)

    # Day 20 -> 80% remaining -> ok
    snap_ok = evaluate_task(cfg, rt, base + timedelta(days=20))
    assert snap_ok.status == STATUS_OK
    assert snap_ok.remaining_pct == 80.0
    assert snap_ok.remaining == 80.0
    assert snap_ok.is_due is False

    # Day 85 -> 15% remaining -> soon (threshold 20%)
    snap_soon = evaluate_task(cfg, rt, base + timedelta(days=85))
    assert snap_soon.status == STATUS_SOON
    assert snap_soon.remaining_pct == 15.0
    assert snap_soon.is_due is False

    # Day 102 -> within 10% grace -> due
    snap_due = evaluate_task(cfg, rt, base + timedelta(days=102))
    assert snap_due.status == STATUS_DUE
    assert snap_due.remaining_pct == 0.0
    assert snap_due.is_due is True

    # Day 120 -> past grace -> overdue
    snap_overdue = evaluate_task(cfg, rt, base + timedelta(days=120))
    assert snap_overdue.status == STATUS_OVERDUE
    assert snap_overdue.overdue_by == 20.0
    assert snap_overdue.is_due is True

    # Snooze 10 days from day 120 -> no longer due
    rt.snooze(base + timedelta(days=120), days=10)
    snap_snoozed = evaluate_task(cfg, rt, base + timedelta(days=120))
    assert snap_snoozed.is_snoozed is True
    assert snap_snoozed.is_due is False
    assert snap_snoozed.remaining == 10.0


def test_evaluate_runtime_hours_and_cycles():
    base = datetime(2026, 2, 1, 8, 0, tzinfo=UTC)
    rt_cfg = TaskConfig(
        task_id="heatpump",
        name="Varmepumpefilter",
        metric_type=METRIC_RUNTIME_HOURS,
        target=50,
        source_entity="climate.living_room",
    )
    rt_state = TaskRuntimeState(
        last_completed=base,
        runtime_hours=42.0,
        active_since=base + timedelta(hours=1),
    )
    # 42 + 3 live hours = 45h -> 5h left -> 10% -> soon
    snap = evaluate_task(rt_cfg, rt_state, base + timedelta(hours=4))
    assert snap.used == 45.0
    assert snap.remaining == 5.0
    assert snap.remaining_pct == 10.0
    assert snap.status == STATUS_SOON

    # Cycles task at target
    cyc_cfg = TaskConfig(
        task_id="vac",
        name="Robotstøvsuger",
        metric_type=METRIC_CYCLES,
        target=10,
        source_entity="vacuum.floor",
    )
    cyc_state = TaskRuntimeState(last_completed=base, cycles=10)
    cyc_snap = evaluate_task(cyc_cfg, cyc_state, base + timedelta(days=5))
    assert cyc_snap.status == STATUS_DUE
    assert cyc_snap.is_due is True

    # Complete resets counters and stores history
    cyc_state.mark_completed(base + timedelta(days=5), used_at_completion=10, note="Ny pose")
    assert cyc_state.cycles == 0
    assert cyc_state.completed_count == 1
    assert cyc_state.history[-1]["note"] == "Ny pose"

    after = evaluate_task(cyc_cfg, cyc_state, base + timedelta(days=5))
    assert after.status == STATUS_OK
    assert after.remaining_pct == 100.0
    assert after.last_note == "Ny pose"


def test_summarize_tasks_orders_by_urgency():
    base = datetime(2026, 3, 1, 10, 0, tzinfo=UTC)
    snaps = {
        "ok_task": evaluate_task(
            TaskConfig("ok_task", "OK Opgave", METRIC_DAYS, 100),
            TaskRuntimeState(base),
            base + timedelta(days=10),
        ),
        "overdue_task": evaluate_task(
            TaskConfig("overdue_task", "Meget Forfalden", METRIC_DAYS, 30),
            TaskRuntimeState(base),
            base + timedelta(days=50),
        ),
        "due_task": evaluate_task(
            TaskConfig("due_task", "Lige Forfalden", METRIC_DAYS, 30),
            TaskRuntimeState(base),
            base + timedelta(days=31),
        ),
        "soon_task": evaluate_task(
            TaskConfig("soon_task", "Snart Klar", METRIC_DAYS, 100),
            TaskRuntimeState(base),
            base + timedelta(days=90),
        ),
    }
    summary = summarize_tasks(snaps)
    assert summary.due_count == 2
    assert summary.overdue_count == 1
    assert summary.soon_count == 1
    assert summary.ok_count == 1
    assert [t.task_id for t in summary.ordered_tasks] == [
        "overdue_task",
        "due_task",
        "soon_task",
        "ok_task",
    ]
    assert summary.next_task is not None
    assert summary.next_task.task_id == "overdue_task"
