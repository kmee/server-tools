# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import base64
import csv
import importlib
import sys
from datetime import date, datetime
from io import BytesIO, StringIO
from types import SimpleNamespace
from unittest import mock

import xlrd
import xlwt
from openpyxl import Workbook

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase
from odoo.tools import mute_logger

from odoo.addons.excel_import_export.models import common as co


def _xlrd2():
    """The module reads .xlsx with openpyxl when xlrd is 2.0 or newer."""
    return mock.patch.object(xlrd, "__VERSION__", "2.0.1")


def _xlsx(rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    for row in rows:
        ws.append(row)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def _xls(rows):
    wb = xlwt.Workbook()
    ws = wb.add_sheet("Sheet1")
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            ws.write(i, j, value)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def _read_csv(content, delimiter=","):
    return list(csv.reader(StringIO(content.decode("utf-8")), delimiter=delimiter))


class TestCsvFromExcel(TransactionCase):
    def test_xlsx_with_dates(self):
        with (
            _xlrd2(),
            mock.patch.object(
                xlrd, "open_workbook", side_effect=xlrd.XLRDError("xlsx")
            ),
        ):
            self._check_xlsx_with_dates()

    def _check_xlsx_with_dates(self):
        content = _xlsx(
            [
                ["day", "moment", "text", "number"],
                [date(2025, 12, 25), datetime(2025, 12, 25, 8, 30, 15), "abc", 3],
                [datetime(2025, 12, 26), None, "d", 1.5],
            ]
        )
        rows = _read_csv(co.csv_from_excel(content, ",", True))
        self.assertEqual(rows[0], ["day", "moment", "text", "number"])
        self.assertEqual(rows[1], ["2025-12-25", "2025-12-25 08:30:15", "abc", "3"])
        # A datetime at midnight is exported as a plain date
        self.assertEqual(rows[2], ["2025-12-26", "", "d", "1.5"])

    def test_xls_file(self):
        content = _xls([["a", "b"], ["x", 2]])
        rows = _read_csv(co.csv_from_excel(content, ";", True), ";")
        self.assertEqual(rows, [["a", "b"], ["x", "2.0"]])

    def test_xlsx_as_text_content(self):
        # Content given as str is read through StringIO and fails to open
        with _xlrd2(), self.assertRaises(Exception):  # noqa: B017
            co.csv_from_excel("not a workbook", ",", True)

    def test_invalid_content(self):
        with _xlrd2(), self.assertRaises(Exception):  # noqa: B017
            co.csv_from_excel(b"not a workbook", ",", True)

    def test_quoting_disabled_with_delimiter_in_data(self):
        content = _xls([["a,b", "c"]])
        with mute_logger("odoo.tools.translate"), self.assertRaises(ValidationError):
            co.csv_from_excel(content, ",", False)

    def test_quoting_disabled(self):
        content = _xls([["a", "c"]])
        self.assertEqual(co.csv_from_excel(content, ",", False), b"a,c\r\n")

    def test_space_delimiter_without_quoting(self):
        content = _xls([["a", "c"]])
        self.assertEqual(co.csv_from_excel(content, " ", False), b"a c\r\n")

    def test_without_openpyxl(self):
        content = _xlsx([["a", "c"]])
        saved = sys.modules.get("openpyxl")
        sys.modules["openpyxl"] = None
        try:
            importlib.reload(co)
            self.assertIsNone(co.load_workbook)
            with (
                _xlrd2(),
                mock.patch.object(
                    xlrd, "open_workbook", side_effect=xlrd.XLRDError("xlsx")
                ),
                self.assertRaises(Exception),
            ):  # noqa: B017
                co.csv_from_excel(content, ",", True)
        finally:
            if saved is not None:
                sys.modules["openpyxl"] = saved
            else:
                sys.modules.pop("openpyxl", None)
            importlib.reload(co)
        self.assertIsNotNone(co.load_workbook)


class TestCellValues(TransactionCase):
    def test_str_to_number(self):
        self.assertEqual(co.str_to_number("2025-12-25"), datetime(2025, 12, 25))
        self.assertEqual(co.str_to_number("12"), 12)
        self.assertEqual(co.str_to_number("1.5"), 1.5)
        self.assertEqual(co.str_to_number("a b"), "a b")

    def test_xlrd_date_cell(self):
        cell = SimpleNamespace(ctype=xlrd.XL_CELL_DATE, value=46016.0)
        self.assertEqual(co._get_cell_value(cell, "date"), "2025-12-25")
        self.assertEqual(co._get_cell_value(cell, "datetime"), "2025-12-25 00:00:00")

    def test_openpyxl_date_cell(self):
        cell = SimpleNamespace(value=datetime(2025, 12, 25, 8, 30))
        self.assertEqual(co._get_cell_value(cell, "date", "%d/%m/%Y"), "2025-12-25")
        self.assertEqual(
            co._get_cell_value(cell, "datetime", "%d/%m/%Y"), "2025-12-25 08:30:00"
        )

    def test_date_cell_not_text_nor_date(self):
        cell = SimpleNamespace(value=12.0)
        self.assertEqual(co._get_cell_value(cell, "date", "%d/%m/%Y"), 12.0)

    def test_text_date_with_seconds(self):
        cell = SimpleNamespace(value=" 25/12/2025 08:30:10 ")
        self.assertEqual(
            co._get_cell_value(cell, "datetime", "%d/%m/%Y"), "2025-12-25 08:30:10"
        )

    def test_numbers_and_text(self):
        def cell_value(value, field_type=False):
            return co._get_cell_value(SimpleNamespace(value=value), field_type)

        self.assertEqual(cell_value("3", "integer"), 3)
        self.assertEqual(cell_value("1,5", "float"), 15.0)
        self.assertEqual(cell_value(" ", "float"), "")
        self.assertEqual(cell_value("x", "float"), "x")
        self.assertEqual(cell_value(7, "many2one"), "7")
        self.assertEqual(cell_value("a", "many2one"), "a")
        self.assertEqual(cell_value("9.0", "char"), "9")
        self.assertEqual(cell_value("t", "char"), "t")
        self.assertEqual(cell_value("", "char"), "")
        self.assertEqual(co._get_cell_value("raw"), "raw")


class TestXlsxImportDates(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("pt_BR")
        patcher = _xlrd2()
        patcher.start()
        cls.addClassCleanup(patcher.stop)
        cls.importer = cls.env["xlsx.import"].with_context(lang="pt_BR")
        cls.instruction = {
            "__IMPORT__": {
                "Sheet1": {
                    "_HEAD_": {"A1": "name", "B1": "symbol"},
                    "rate_ids": {"A3": "name", "B3": "rate"},
                }
            }
        }
        cls.template = cls.env["xlsx.template"].create(
            {
                "name": "Currency import",
                "res_model": "res.currency",
                "input_instruction": str(cls.instruction),
            }
        )

    def _import(self, content, template=None):
        return self.importer.import_xlsx(
            base64.b64encode(content), template or self.template
        )

    def _check_currency(self, currency):
        self.assertEqual(currency.name, "ZZZ")
        self.assertEqual(currency.symbol, "Z$")
        rates = currency.rate_ids.sorted("name")
        self.assertEqual(rates.mapped("name"), [date(2025, 12, 25), date(2025, 12, 26)])
        self.assertEqual(rates.mapped("rate"), [1.5, 2.0])

    def test_import_xlsx_text_dates(self):
        content = _xlsx(
            [
                ["ZZZ", "Z$"],
                [],
                ["25/12/2025", 1.5],
                ["26/12/2025", 2.0],
            ]
        )
        self._check_currency(self._import(content))

    def test_import_xlsx_real_dates(self):
        content = _xlsx(
            [
                ["ZZZ", "Z$"],
                [],
                [date(2025, 12, 25), 1.5],
                [date(2025, 12, 26), 2.0],
            ]
        )
        self._check_currency(self._import(content))

    def test_import_xls_text_dates(self):
        content = _xls(
            [
                ["ZZZ", "Z$"],
                ["", ""],
                ["25/12/2025", 1.5],
                ["26/12/2025", 2.0],
            ]
        )
        self._check_currency(self._import(content))

    def test_import_post_import_operation(self):
        instruction = {
            "__IMPORT__": {
                "Sheet1": {
                    "_HEAD_": {"A1": "name", "B1": "symbol"},
                    "rate_ids": {"A3": "name", "B3": "rate"},
                }
            },
            "__POST_IMPORT__": "${object.write(dict(symbol='ZZ'))}",
        }
        template = self.env["xlsx.template"].create(
            {
                "name": "Currency import with post import",
                "res_model": "res.currency",
                "input_instruction": str(instruction),
            }
        )
        content = _xlsx([["ZZZ", "Z$"], [], ["25/12/2025", 1.5], ["26/12/2025", 2.0]])
        currency = self._import(content, template)
        self.assertEqual(currency.symbol, "ZZ")

    def test_import_replaces_existing_lines(self):
        content = _xlsx([["ZZZ", "Z$"], [], ["25/12/2025", 1.5], ["26/12/2025", 2.0]])
        currency = self._import(content)
        content = _xlsx([["ZZZ", "Z$"], [], ["27/12/2025", 3.0]])
        record = self.importer.import_xlsx(
            base64.b64encode(content), self.template, "res.currency", currency.id
        )
        self.assertEqual(record.rate_ids.mapped("name"), [date(2025, 12, 27)])

    def test_head_cell_outside_sheet_is_empty(self):
        instruction = {
            "__IMPORT__": {
                "Sheet1": {
                    "_HEAD_": {"A1": "name", "B1": "symbol", "Z99": "full_name"},
                    "rate_ids": {"A3": "name", "B3": "rate"},
                }
            }
        }
        template = self.env["xlsx.template"].create(
            {
                "name": "Currency import with empty head",
                "res_model": "res.currency",
                "input_instruction": str(instruction),
            }
        )
        content = _xls([["ZZZ", "Z$"], ["", ""], ["25/12/2025", 1.5]])
        currency = self._import(content, template)
        self.assertEqual(currency.name, "ZZZ")

    def test_sheet_not_found(self):
        instruction = {"__IMPORT__": {"Other": {"_HEAD_": {"A1": "name"}}}}
        template = self.env["xlsx.template"].create(
            {
                "name": "Currency import without sheet",
                "res_model": "res.currency",
                "input_instruction": str(instruction),
            }
        )
        content = _xlsx([["ZZZ"]])
        with self.assertRaises(KeyError):
            self._import(content, template)

    def test_invalid_file(self):
        with self.assertRaises(ValidationError):
            self.importer._load_workbook(b"not a workbook", True)
        with self.assertRaises(xlrd.XLRDError):
            self.importer._load_workbook(b"not a workbook", False)
        with self.assertRaises(ValidationError):
            self._import(b"not a workbook")

    def test_import_errors_are_raised(self):
        # A currency without name can not be created
        content = _xlsx([["", "Z$"], [], ["25/12/2025", 1.5]])
        with mute_logger("odoo.sql_db"), self.assertRaises(ValidationError):
            self._import(content)

    def test_template_validations(self):
        content = base64.b64encode(_xlsx([["ZZZ"]]))
        with self.assertRaises(ValidationError):
            self.importer.import_xlsx(content, self.template, "res.partner")
        empty = self.env["xlsx.template"].create(
            {
                "name": "Empty",
                "res_model": "res.currency",
                "input_instruction": str({"__IMPORT__": {}}),
            }
        )
        with self.assertRaises(ValidationError):
            self.importer.import_xlsx(content, empty)

    def test_is_xlsx_file(self):
        self.assertFalse(self.importer._is_xlsx_file(b""))
        self.assertFalse(self.importer._is_xlsx_file(_xls([["a"]])))
        self.assertTrue(self.importer._is_xlsx_file(_xlsx([["a"]])))

    def test_is_xlsx_file_with_old_xlrd(self):
        # xlrd older than 2.0 reads .xlsx itself
        with mock.patch.object(xlrd, "__VERSION__", "1.2.0"):
            self.assertFalse(self.importer._is_xlsx_file(_xlsx([["a"]])))
