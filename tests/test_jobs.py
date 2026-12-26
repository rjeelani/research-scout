"""The background search reports progress, and an interrupted one is noticed."""
import time

import pytest

import jobs


def test_search_lifecycle():
    assert jobs.status() == {}
    with jobs.Search("discover") as search:
        search.report("Reading", 0.5)
        assert jobs.status()["state"] == "running" and jobs.status()["progress"] == 0.5
        assert jobs.start("discover") is False
        search.report("Reading failed: site down", 0.6)
    done = jobs.status()
    assert done["state"] == "finished" and done["problems"] == ["Reading failed: site down"]


def test_killed_search_is_reported_as_stopped():
    jobs._write({"state": "running", "updated": time.time() - 60})
    assert jobs.status()["state"] == "stopped"


def test_failed_search_is_not_called_finished():
    with pytest.raises(ValueError):
        with jobs.Search("enrich"):
            raise ValueError("boom")
    assert jobs.status()["state"] == "stopped" and jobs.status()["problems"] == ["boom"]


def test_only_the_professors_we_know_are_linked_to_papers(make_pi):
    from scraper.pubmed import _known_leads
    people = {"smith": [(1, "Jane Smith")], "lee": [(2, "Dan Lee"), (3, "Daniel Lee")]}
    places = {"Jane Smith": "University of Toronto", "Dan Lee": "Toronto", "Mid Author": "Toronto"}
    paper = {"authors": ["Jane Smith", "Mid Author", "Dan Lee"], "affiliations": places}
    assert _known_leads(paper, people) == {1}
    assert _known_leads({"authors": ["Jane Smith"], "affiliations": {"Jane Smith": "Boston"}}, people) == set()


def test_address_printed_beside_the_author_is_kept(make_pi):
    from database import get_investigator
    from scraper.pubmed import _keep_printed_address
    jane, known = make_pi(email=""), make_pi("Bob Jones", "bob.jones@utoronto.ca")
    papers = [{"year": 2020, "affiliations": {"Jane Smith": "Toronto. jane.smith@old.utoronto.ca"}},
              {"year": 2025, "affiliations": {"Ann Lee": "Toronto. ann.lee@sickkids.ca",
                                              "Jane Smith": "SickKids, Toronto. Electronic address: jane.smith@sickkids.ca.",
                                              "Bob Jones": "Toronto. bob.jones@sickkids.ca"}}]
    for person in (jane, known):
        _keep_printed_address(person["id"], papers)
    assert get_investigator(jane["id"])["email"] == "jane.smith@sickkids.ca"
    assert get_investigator(known["id"])["email"] == "bob.jones@utoronto.ca"
