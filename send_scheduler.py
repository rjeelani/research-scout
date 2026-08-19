import random
import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# DEPRECATED: This module is dead code. Time-staggered sending was never integrated
# into the actual send loop. The orchestrator sends immediately when conditions are met.
# Kept for test compatibility. Do not import in production code.

OPTIMAL_HOURS = list(range(9, 12))
OPTIMAL_DAYS = [0, 1, 2, 3, 4]
MAX_PER_HOUR = 5
MAX_PER_DAY = 20
STAGGER_MINUTES = 12


def get_next_send_time(existing_sends=None):
    now = datetime.now()
    target = _find_next_optimal_slot(now, existing_sends or [])
    return target


def _find_next_optimal_slot(now, existing_sends):
    candidate = now + timedelta(minutes=random.randint(5, 30))

    for _ in range(100):
        if _is_optimal_slot(candidate, existing_sends):
            return candidate
        candidate += timedelta(minutes=random.randint(15, 60))

    return now + timedelta(hours=1)


def _is_optimal_slot(dt, existing_sends):
    if dt.weekday() not in OPTIMAL_DAYS:
        return False

    if dt.hour not in OPTIMAL_HOURS:
        return False

    recent_sends = [s for s in existing_sends if dt - timedelta(hours=1) <= s <= dt]
    if len(recent_sends) >= MAX_PER_HOUR:
        return False

    day_start = dt.replace(hour=0, minute=0, second=0, microsecond=0)
    day_sends = [s for s in existing_sends if s >= day_start]
    if len(day_sends) >= MAX_PER_DAY:
        return False

    return True


def calculate_stagger_delay(send_index):
    base_delay = STAGGER_MINUTES
    jitter = random.randint(-3, 3)
    return base_delay + jitter


def is_within_rate_limit(recent_send_count_24h, recent_send_count_1h):
    if recent_send_count_24h >= MAX_PER_DAY:
        return False, "Daily limit reached"
    if recent_send_count_1h >= MAX_PER_HOUR:
        return False, "Hourly limit reached"
    return True, "OK"


def get_send_schedule_for_batch(batch_size, existing_sends=None):
    existing = existing_sends or []
    schedule = []
    now = datetime.now()

    for i in range(batch_size):
        send_time = _find_next_optimal_slot(now, existing + schedule)
        schedule.append(send_time)
        now = send_time + timedelta(minutes=STAGGER_MINUTES)

    return schedule
