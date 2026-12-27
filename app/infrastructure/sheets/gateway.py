import re
from collections.abc import Iterable
from functools import cached_property
from urllib.parse import urlparse

import gspread
from google.oauth2.service_account import Credentials

from app.application.admin.ports import ScheduleRows
from app.config import SheetsSettings

SHEETS = "https://www.googleapis.com/auth/spreadsheets"


def book_id(value: str) -> str:
    if value.startswith("https://docs.google.com/"):
        value = urlparse(value).path.partition("/d/")[2].split("/")[0]
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", value):
        raise ValueError("Укажите ID или URL Google Sheets")
    return value


def schedule_rows(rows):
    if not rows or [v.strip().casefold() for v in rows[0][7:9]] != ["врач (имя)", "ассистент (имя)"]:
        raise ValueError("Проверьте заголовки H и I в исходном графике")
    result = ScheduleRows(len(rows) - 1)
    for raw in rows[1:]:
        row = [str(v).strip() for v in (list(raw) + [""] * 9)[:9]]
        # Empty chairs still have date, slot, room and sometimes lookup errors in D:F.
        vacant = row[8].casefold() in ("", "n")
        if row[7].casefold() in ("", "n") and vacant and (not row[3].strip("-") or row[3] in ("#N/A", "#Н/Д")):
            if row[6] and not row[3].strip("-") and not row[7] and not row[4].strip("-"):
                result.empty_chairs.add((row[2], row[1], row[6]))
            continue
        if vacant and not row[4].strip("-"):
            row[4] = row[8] = ""
        result.append(row)
    if not result:
        raise ValueError("Пустой график")
    return result


class SheetsGateway:
    """Thin wrapper over gspread to isolate IO with Google Sheets."""

    def __init__(self, settings: SheetsSettings):
        self.settings = settings
        if settings.schedule_table:
            source = book_id(settings.schedule_table)
            if settings.main_table and book_id(settings.main_table) == source:
                raise ValueError("График и таблица выгрузки должны быть разными документами")

    def _client(self, scope: str) -> gspread.Client:
        creds = Credentials.from_service_account_file(str(self.settings.credentials_path), scopes=[scope])
        client = gspread.authorize(creds)
        client.set_timeout((10, 60))
        return client

    @cached_property
    def spreadsheet(self):
        ref = self.settings.main_table
        if not ref:
            return None
        # Older installations may still use a title. Do not search Drive for direct imports.
        if (
            not self.settings.schedule_table
            and not ref.startswith("https://")
            and not re.fullmatch(r"[a-zA-Z0-9_-]{25,}", ref)
        ):
            lookup = self._client("https://www.googleapis.com/auth/drive.metadata.readonly")
            matches = lookup.list_spreadsheet_files(title=ref)
            if len(matches) != 1:
                raise ValueError("Укажите уникальный ID таблицы бота")
            ref = matches[0]["id"]
        return self._client(SHEETS).open_by_key(book_id(ref))

    @cached_property
    def schedule(self):
        return self._client(SHEETS + ".readonly").open_by_key(book_id(self.settings.schedule_table))

    # --- Readers ---
    def positions_enabled(self) -> bool:
        return self.settings.positions_export

    def export_workers(self, headers: list[str], rows: list[list[str]]) -> None:
        if not self.spreadsheet:
            raise RuntimeError("TABLE is required")
        name = self.settings.workers_export_sheet
        if headers[0] == "Имя графика":
            name += " — график"
        try:
            sheet = self.spreadsheet.worksheet(name)
        except gspread.WorksheetNotFound:
            sheet = self.spreadsheet.add_worksheet(title=name, rows=max(100, len(rows) + 1), cols=max(6, len(headers)))
        previous = sheet.get_all_values()
        # Respect the existing export layout. Telegram IDs never leave the database.
        if headers == ["ID", "ФИО", "Специальность", "Телефон", "Активен"]:
            layout = previous[0] if previous else [*headers, "Telegram ID"]
            for i, column in enumerate(layout):
                if (
                    column.strip().lower().replace("_", " ") in {"chat id", "telegram id"}
                    and layout[:i] + layout[i + 1 :] == headers
                ):
                    headers = layout
                    rows = [row[:i] + [""] + row[i:] for row in rows]
                    break
        if previous and previous[0] != headers:
            raise ValueError("Unexpected columns on staff export sheet")
        values = [headers, *rows]
        if len(values) > sheet.row_count:
            sheet.resize(rows=len(values))
        values.extend([[""] * len(headers) for _ in range(len(previous) - len(values))])
        sheet.update(values=values, range_name="A1", raw=True)

    def read_pairs(self) -> list[list[str]]:
        worksheet = self._require_main_sheet(self.settings.pairs_sheet)
        return worksheet.get_all_values()[1:]

    def read_surveys(self) -> list[list[str]]:
        worksheet = self._require_main_sheet(self.settings.surveys_sheet)
        return worksheet.get_all_values()[1:]

    def read_shifts(self) -> list[list[str]]:
        if self.settings.schedule_table:
            worksheet = self.schedule.worksheet(self.settings.schedule_sheet)
            return schedule_rows(worksheet.get("A:I"))
        worksheet = self._require_main_sheet(self.settings.shifts_source_sheet)
        rows = worksheet.get_all_values()
        headers = [x.strip().casefold() for x in rows[0][7:9]] if rows else []
        if headers == ["врач (имя)", "ассистент (имя)"]:
            return [(row + [""] * 9)[:9] for row in rows[1:]]
        if any(headers) or self.settings.require_aliases:
            raise ValueError("Проверьте заголовки H и I в расписании")
        return [row[:7] for row in rows[1:]]

    def read_sheet_rows(self, sheet_name: str) -> list[list[str]]:
        worksheet = self._require_knowledge_sheet(sheet_name)
        return worksheet.get_all_values()

    def list_sheet_titles(self) -> list[str]:
        spreadsheet = self._require_knowledge_spreadsheet()
        return [worksheet.title for worksheet in spreadsheet.worksheets()]

    # --- Writers ---
    def export_shifts(self, headers: list[str], rows: Iterable[list[str]]) -> None:
        worksheet = self._require_main_sheet(self.settings.shift_report_sheet)
        existing = worksheet.get_all_values()
        if not existing:
            worksheet.append_row(headers)
        worksheet.format(
            "D:D",
            {
                "numberFormat": {
                    "type": "DATE",
                    "pattern": "dd.MM.yyyy",
                }
            },
        )
        if rows:
            worksheet.append_rows(list(rows), value_input_option="USER_ENTERED")

    # --- Helpers ---
    def _require_main_sheet(self, name: str):
        if not self.spreadsheet:
            raise RuntimeError("Main spreadsheet is not configured (TABLE env missing)")
        return self.spreadsheet.worksheet(name)

    def _require_knowledge_sheet(self, name: str):
        return self._require_knowledge_spreadsheet().worksheet(name)

    def _require_knowledge_spreadsheet(self):
        if not self.settings.knowledge_table:
            raise RuntimeError("Knowledge spreadsheet is not configured (KNOWLEDGE_TABLE env missing)")
        return self._client(SHEETS + ".readonly").open_by_key(book_id(self.settings.knowledge_table))
