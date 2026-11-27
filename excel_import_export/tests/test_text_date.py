# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from types import SimpleNamespace

from odoo.tests.common import TransactionCase

from odoo.addons.excel_import_export.models import common as co


class TestTextDate(TransactionCase):
    def test_text_date_with_language_format(self):
        cell = SimpleNamespace(value="25/12/2025")
        value = co._get_cell_value(cell, "date", "%d/%m/%Y")
        self.assertEqual(value, "2025-12-25")

    def test_text_datetime_with_language_format(self):
        cell = SimpleNamespace(value="25/12/2025 08:30")
        value = co._get_cell_value(cell, "datetime", "%d/%m/%Y")
        self.assertEqual(value, "2025-12-25 08:30:00")
        cell = SimpleNamespace(value="25/12/2025")
        value = co._get_cell_value(cell, "datetime", "%d/%m/%Y")
        self.assertEqual(value, "2025-12-25 00:00:00")

    def test_text_date_kept_when_it_does_not_match(self):
        cell = SimpleNamespace(value="2025-12-25")
        value = co._get_cell_value(cell, "date", "%d/%m/%Y")
        self.assertEqual(value, "2025-12-25")
        cell = SimpleNamespace(value="not a date")
        value = co._get_cell_value(cell, "date", "%d/%m/%Y")
        self.assertEqual(value, "not a date")

    def test_text_date_without_format_is_unchanged(self):
        cell = SimpleNamespace(value="25/12/2025")
        self.assertEqual(co._get_cell_value(cell, "date"), "25/12/2025")

    def test_user_language_date_format(self):
        self.env["res.lang"]._activate_lang("pt_BR")
        xlsx_import = self.env["xlsx.import"].with_context(lang="pt_BR")
        self.assertEqual(xlsx_import._get_date_format(), "%d/%m/%Y")
