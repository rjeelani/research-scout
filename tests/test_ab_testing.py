"""Tests for ab_testing.py — A/B test framework."""
import pytest

def test_start_ab_test_returns_id(mock_db):
    from ab_testing import start_ab_test
    test_id = start_ab_test("Test Variant", "Template A", "Template B")
    assert isinstance(test_id, int)
    assert test_id > 0

def test_assign_variant_returns_ab(mock_db):
    from ab_testing import start_ab_test, assign_variant
    test_id = start_ab_test("Variant Test", "A template", "B template")
    variant = assign_variant(test_id)
    assert variant in ("A", "B")

def test_assign_variant_balanced(mock_db):
    from ab_testing import start_ab_test, assign_variant, record_send
    test_id = start_ab_test("Balance Test", "A", "B")
    counts = {"A": 0, "B": 0}
    for _ in range(100):
        v = assign_variant(test_id)
        counts[v] += 1
        record_send(test_id, v)
    assert 35 <= counts["A"] <= 65
    assert 35 <= counts["B"] <= 65

def test_record_send_increments(mock_db):
    from ab_testing import start_ab_test, assign_variant, record_send, get_ab_test
    test_id = start_ab_test("Send Test", "A", "B")
    variant = assign_variant(test_id)
    record_send(test_id, variant)
    test = get_ab_test(test_id)
    if variant == "A":
        assert test["a_sent"] >= 1
    else:
        assert test["b_sent"] >= 1

def test_record_reply_increments(mock_db):
    from ab_testing import start_ab_test, assign_variant, record_send, record_reply, get_ab_test
    test_id = start_ab_test("Reply Test", "A", "B")
    variant = assign_variant(test_id)
    record_send(test_id, variant)
    record_reply(test_id, variant)
    test = get_ab_test(test_id)
    if variant == "A":
        assert test["a_replied"] >= 1
    else:
        assert test["b_replied"] >= 1

def test_analyze_returns_dict(mock_db):
    from ab_testing import start_ab_test, analyze_ab_test
    test_id = start_ab_test("Analyze Test", "A", "B")
    result = analyze_ab_test(test_id)
    assert isinstance(result, dict)
