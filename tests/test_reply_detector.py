import pytest


def test_classify_positive():
    from reply_detector import classify_reply
    result = classify_reply("I would be happy to meet with you. Let's meet next week to discuss the position.")
    assert result == "positive"


def test_classify_negative():
    from reply_detector import classify_reply
    result = classify_reply("I am not accepting students this year. Unfortunately, there are no openings in the lab.")
    assert result == "negative"


def test_classify_auto_reply():
    from reply_detector import classify_reply
    result = classify_reply("I am currently out of office until Monday and will respond soon.")
    assert result == "auto_reply"


def test_classify_neutral():
    from reply_detector import classify_reply
    result = classify_reply("Thanks for your email.")
    assert result == "neutral"


def test_classify_empty_body():
    from reply_detector import classify_reply
    result = classify_reply("")
    assert result == "neutral"


def test_classify_likely_positive():
    from reply_detector import classify_reply
    result = classify_reply("I am interested in your work and would like to learn more.")
    assert result == "likely_positive"


def test_classify_likely_negative():
    from reply_detector import classify_reply
    result = classify_reply("I cannot take on any more students right now.")
    assert result == "likely_negative"
