"""The demo works by itself and can never reach real data, settings or people."""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_demo_settings_are_separate_and_sending_stays_off():
    code = ("import config, os; assert config.DATA_DIR.endswith('demo_data') and 'demo_data' in config.CONFIG_PATH; "
            "assert 'demo_data' in config.DB_PATH and 'demo_data' in config.GMAIL_TOKEN_PATH; "
            "assert config.DRY_RUN is True; print(config.CONTACT_NAME)")
    env = {**os.environ, "RESEARCHSCOUT_DEMO": "1", "DRY_RUN": "false", "NAME": ""}
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, check=True, timeout=60)


def test_demo_fills_and_drafts(monkeypatch):
    import config
    import demo
    from database import get_email_drafts, get_investigators
    from sending import send_draft
    monkeypatch.setattr(config, "DEMO", True)
    demo.seed()
    demo.seed()  # a second start changes nothing
    people = get_investigators()
    assert len(people) == len(demo.PEOPLE) and all(p["email"].endswith("@example.edu") for p in people)
    drafts = get_email_drafts("draft")
    assert len(drafts) == 3 and any("which you co-authored" in d["draft_text"] for d in drafts)
    config.save_settings(dry_run=False)
    assert config.DRY_RUN is True and send_draft(drafts[0]["id"]).status == "blocked"


def test_demo_data_cannot_be_added_to_a_real_database():
    import demo
    with pytest.raises(RuntimeError):
        demo.seed()


def test_no_module_points_at_real_data_in_the_demo():
    code = """
import glob, importlib, os, config
real = os.path.join(config.BASE_DIR, 'data')
names = [os.path.splitext(f)[0] for f in glob.glob('*.py')] + ['scraper.' + os.path.splitext(os.path.basename(f))[0] for f in glob.glob('scraper/[a-z]*.py')]
for name in names:
    if name in ('app', 'home', 'run', 'demo'):
        continue
    for key, value in vars(importlib.import_module(name)).items():
        assert not (isinstance(value, str) and (value == real or value.startswith(real + os.sep))), (name, key, value)
"""
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**os.environ, "RESEARCHSCOUT_DEMO": "1"}, check=True, timeout=60)
