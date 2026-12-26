"""Shared result types for email transports."""
from dataclasses import dataclass


class UncertainSend(Exception):
    """The email may or may not have gone out, so it must not be retried automatically."""


@dataclass
class Delivery:
    status: str  # "sent", "failed" or "uncertain"
    message: str = ""
    message_id: str = ""
    thread_id: str = ""

    @property
    def ok(self):
        return self.status == "sent"
