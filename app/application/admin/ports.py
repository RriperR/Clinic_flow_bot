from collections.abc import Iterable
from typing import Protocol


class ScheduleRows(list[list[str]]):
    """Preserve explicit vacancies even when a day contains no staffed chairs."""

    def __init__(self, source_size: int):
        super().__init__()
        self.empty_chairs: set[tuple[str, str, str]] = set()
        self.source_size = source_size


class AdminSyncGateway(Protocol):
    def positions_enabled(self) -> bool: ...
    def export_workers(self, headers: list[str], rows: list[list[str]]) -> None: ...
    def read_pairs(self) -> list[list[str]]: ...
    def read_surveys(self) -> list[list[str]]: ...
    def read_shifts(self) -> list[list[str]]: ...
    def export_shifts(self, headers: list[str], rows: Iterable[list[str]]) -> None: ...
