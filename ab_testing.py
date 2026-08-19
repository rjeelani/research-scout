import random
import logging
from datetime import datetime
from database import (
    create_ab_test, get_ab_test, get_running_ab_tests,
    update_ab_test, increment_ab_test_field
)

logger = logging.getLogger(__name__)


def start_ab_test(test_name, variant_a_template, variant_b_template):
    test_id = create_ab_test(test_name, variant_a_template, variant_b_template)
    logger.info(f"Created A/B test '{test_name}' with id {test_id}")
    return test_id


def assign_variant(test_id):
    test = get_ab_test(test_id)
    if not test:
        return "A"

    if test["status"] != "running":
        return test.get("winner") or "A"

    if test["a_sent"] <= test["b_sent"]:
        return "A"
    else:
        return "B"


def record_send(test_id, variant):
    field = "a_sent" if variant == "A" else "b_sent"
    increment_ab_test_field(test_id, field)


def record_reply(test_id, variant):
    field = "a_replied" if variant == "A" else "b_replied"
    increment_ab_test_field(test_id, field)


def analyze_ab_test(test_id):
    test = get_ab_test(test_id)
    if not test:
        return None

    a_sent = test["a_sent"]
    b_sent = test["b_sent"]
    a_replied = test["a_replied"]
    b_replied = test["b_replied"]

    if a_sent < 10 or b_sent < 10:
        return {"status": "insufficient_data", "a_sent": a_sent, "b_sent": b_sent}

    a_rate = a_replied / a_sent if a_sent > 0 else 0
    b_rate = b_replied / b_sent if b_sent > 0 else 0

    confidence = _chi_squared_test(a_sent, a_replied, b_sent, b_replied)

    result = {
        "a_rate": round(a_rate * 100, 1),
        "b_rate": round(b_rate * 100, 1),
        "a_sent": a_sent,
        "b_sent": b_sent,
        "a_replied": a_replied,
        "b_replied": b_replied,
        "confidence": round(confidence, 3),
    }

    if confidence > 0.95:
        winner = "A" if a_rate > b_rate else "B"
        update_ab_test(test_id, status="completed", winner=winner, confidence=confidence)
        result["winner"] = winner
        result["status"] = "completed"
        logger.info(f"A/B test '{test['test_name']}' completed. Winner: {winner} (confidence: {confidence:.3f})")
    else:
        result["status"] = "running"
        update_ab_test(test_id, confidence=confidence)

    return result


def analyze_all_running_tests():
    tests = get_running_ab_tests()
    results = []
    for test in tests:
        result = analyze_ab_test(test["id"])
        if result:
            result["test_name"] = test["test_name"]
            results.append(result)
    return results


def _chi_squared_test(n1, x1, n2, x2):
    import math

    if n1 == 0 or n2 == 0:
        return 0.0

    p1 = x1 / n1
    p2 = x2 / n2
    p_pool = (x1 + x2) / (n1 + n2)

    if p_pool == 0 or p_pool == 1:
        return 0.0

    expected1_success = n1 * p_pool
    expected1_fail = n1 * (1 - p_pool)
    expected2_success = n2 * p_pool
    expected2_fail = n2 * (1 - p_pool)

    if expected1_success == 0 or expected1_fail == 0 or expected2_success == 0 or expected2_fail == 0:
        return 0.0

    chi2 = (
        ((x1 - expected1_success) ** 2) / expected1_success +
        ((n1 - x1 - expected1_fail) ** 2) / expected1_fail +
        ((x2 - expected2_success) ** 2) / expected2_success +
        ((n2 - x2 - expected2_fail) ** 2) / expected2_fail
    )

    if chi2 > 6.635:
        return 0.99
    elif chi2 > 5.024:
        return 0.975
    elif chi2 > 3.841:
        return 0.95
    elif chi2 > 2.706:
        return 0.90
    elif chi2 > 1.323:
        return 0.75
    else:
        return 0.5
