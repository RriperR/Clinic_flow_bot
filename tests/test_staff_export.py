from unittest.mock import AsyncMock, Mock

from app.application.admin.sync_use_case import AdminSyncService
from app.domain.entities import Worker
from app.infrastructure.sheets.gateway import SheetsGateway


async def test_staff_export_active_only_and_no_telegram_identifiers():
    source = AsyncMock()
    source.list_all.return_value = [Worker(id=5, full_name="Тест", is_active=True, chat_id="999")]
    gateway = Mock()
    service = AdminSyncService(gateway, source, Mock(), Mock(), Mock())
    await service.export_workers()
    source.list_all.assert_awaited_once_with(include_inactive=False)
    assert gateway.export_workers.call_args.args[1] == [["5", "Тест", "", "", "Да"]]


def test_export_replaces_old_rows_without_clearing_sheet():
    gateway = Mock()
    sheet = gateway.spreadsheet.worksheet.return_value
    sheet.row_count = 100
    sheet.get_all_values.return_value = [["Имя"], ["1"], ["2"]]
    SheetsGateway.export_workers(gateway, ["Имя"], [["=пример"]])
    sheet.update.assert_called_once_with(values=[["Имя"], ["=пример"], [""]], range_name="A1", raw=True)
    sheet.clear.assert_not_called()


def test_keep_staff_layout_and_blank_telegram_column():
    gateway = Mock()
    sheet = gateway.spreadsheet.worksheet.return_value
    sheet.row_count = 100
    headers = ["ID", "ФИО", "Специальность", "Телефон", "Активен"]
    row = ["1", "А", "Врач", "", "Да"]
    for layout in (headers, ["ID", "ФИО", "chat_id", *headers[2:]]):
        sheet.get_all_values.return_value = [layout]
        SheetsGateway.export_workers(gateway, headers, [row])
        expected = row if layout == headers else [*row[:2], "", *row[2:]]
        assert sheet.update.call_args.kwargs["values"] == [layout, expected]
