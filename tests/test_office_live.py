import sys
import unittest
from pathlib import PureWindowsPath
from types import SimpleNamespace
from unittest.mock import Mock, patch

import office_live


def collection(*documents):
    return SimpleNamespace(Count=len(documents), Item=lambda index: documents[index - 1])


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.table = Mock()
        self.table.IsRunning.return_value = 1  # S_FALSE: no registered file moniker
        self.com = SimpleNamespace(
            com_error=OSError,
            IID_IDispatch=object(),
            CreateFileMoniker=Mock(),
            GetRunningObjectTable=lambda: self.table,
        )
        self.client = SimpleNamespace(Dispatch=Mock(), GetActiveObject=Mock())
        modules = {
            "pythoncom": self.com,
            "win32com": SimpleNamespace(client=self.client),
            "win32com.client": self.client,
        }
        for patcher in (patch.dict(sys.modules, modules), patch.object(sys, "platform", "win32")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_workbook_selection_uses_full_path(self):
        other = SimpleNamespace(FullName="C:/archive/budget.xlsx", ReadOnly=False)
        target = SimpleNamespace(FullName="C:/current/budget.xlsx", ReadOnly=False)
        self.client.GetActiveObject.return_value = SimpleNamespace(Workbooks=collection(other, target))
        result = office_live.attach_open_workbook(PureWindowsPath("c:/CURRENT/Budget.xlsx"))
        self.assertIs(result, target)
        self.client.GetActiveObject.assert_called_once_with("Excel.Application")

    def test_registered_file_uses_owning_instance(self):
        target = SimpleNamespace(FullName="C:/work/report.pptx", ReadOnly=False)
        self.table.IsRunning.return_value = 0
        self.client.Dispatch.return_value = SimpleNamespace(
            Application=SimpleNamespace(Presentations=collection(target))
        )
        self.assertIs(office_live.attach_open_presentation(target.FullName), target)
        self.client.GetActiveObject.assert_not_called()

    def test_word_document_is_attached_through_running_word(self):
        target = SimpleNamespace(FullName="C:/work/agenda.docx", ReadOnly=False)
        self.client.GetActiveObject.return_value = SimpleNamespace(Documents=collection(target))
        self.assertIs(office_live.attach_open_document(target.FullName), target)
        self.client.GetActiveObject.assert_called_once_with("Word.Application")

    def test_cloud_url_matches_exactly(self):
        target = SimpleNamespace(FullName="https://tenant.example/docs/Review.pptx", ReadOnly=False)
        self.client.GetActiveObject.return_value = SimpleNamespace(Presentations=collection(target))
        self.assertIs(office_live.attach_open_presentation(target.FullName), target)
        with self.assertRaisesRegex(office_live.AttachmentError, "No matching"):
            office_live.attach_open_presentation(target.FullName.lower())
        self.com.CreateFileMoniker.assert_not_called()

    def test_read_only_and_missing_targets_stop(self):
        target = SimpleNamespace(FullName="C:/docs/report.xlsx", ReadOnly=True)
        self.client.GetActiveObject.return_value = SimpleNamespace(Workbooks=collection(target))
        with self.assertRaisesRegex(office_live.AttachmentError, "read-only"):
            office_live.attach_open_workbook(target.FullName)
        with self.assertRaisesRegex(office_live.AttachmentError, "No matching"):
            office_live.attach_open_workbook("C:/other/report.xlsx")

    def test_basename_and_unreachable_app_stop(self):
        with self.assertRaises(ValueError):
            office_live.attach_open_workbook("budget.xlsx")
        self.client.GetActiveObject.assert_not_called()
        self.client.GetActiveObject.side_effect = OSError("unavailable")
        with self.assertRaisesRegex(office_live.AttachmentError, "unavailable"):
            office_live.attach_open_workbook("C:/work/budget.xlsx")

    def test_requires_windows_desktop(self):
        with patch.object(sys, "platform", "darwin"):
            with self.assertRaisesRegex(office_live.AttachmentError, "Windows desktop"):
                office_live.attach_open_workbook("C:/work/budget.xlsx")
