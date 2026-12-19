"""The tools the pipeline calls. Local today; an MCP-backed version can implement the same interface."""
from typing import Protocol

from .escalation import check_escalation_rules as _check_escalation_rules
from .lockers import check_locker_availability as _check_locker_availability


class ToolGateway(Protocol):
    def lookup_customer_profile(self, customer_id: str) -> dict | None: ...
    def get_customer_name(self, customer_id: str) -> str | None: ...
    def check_locker_availability(self, zip_code: str, package_size: str) -> list[dict]: ...
    def search_playbook(self, query: str) -> list[dict]: ...
    def check_escalation_rules(self, **kwargs) -> dict: ...


class LocalTools:
    """In-process implementation. `playbook` is any object with search(query, k)."""

    def __init__(self, customers, lockers, playbook, playbook_k: int = 3):
        self._customers, self._lockers = customers, lockers
        self._playbook, self._k = playbook, playbook_k

    def lookup_customer_profile(self, customer_id):
        return self._customers.get(customer_id, include_name=False)

    def get_customer_name(self, customer_id):
        profile = self._customers.get(customer_id, include_name=True)
        return profile.get("name") if profile else None

    def check_locker_availability(self, zip_code, package_size):
        return _check_locker_availability(self._lockers.by_zip(zip_code), package_size)

    def search_playbook(self, query):
        return self._playbook.search(query, k=self._k)

    def check_escalation_rules(self, **kwargs):
        return _check_escalation_rules(**kwargs)