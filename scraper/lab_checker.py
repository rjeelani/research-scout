"""Kept for existing imports: lab sites are read by scraper.availability."""
from scraper.availability import detect_all_availability


def check_lab_sites():
    return detect_all_availability()
