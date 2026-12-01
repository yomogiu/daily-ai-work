"""Attach to an existing, editable Excel workbook or PowerPoint presentation."""

import ntpath
import os
import sys
from pathlib import PureWindowsPath


class AttachmentError(RuntimeError):
    """The requested live Office document could not be selected for editing."""


def _identity(path):
    if path.startswith("https://"):
        return path  # Office may report a SharePoint URL as the document's FullName.
    if PureWindowsPath(path).is_absolute():
        return ntpath.normcase(ntpath.normpath(path))
    return None


def _attach(path, program, collection):
    path = os.fsdecode(path)
    target = _identity(path)
    if target is None:
        raise ValueError("Supply the absolute Windows path or exact HTTPS FullName shown by Office.")
    if sys.platform != "win32":
        raise AttachmentError("Run this helper in the Windows desktop session where Office is open.")

    import pythoncom
    from win32com.client import Dispatch, GetActiveObject

    try:
        app = None
        if not path.startswith("https://"):
            # A file moniker can identify the owning process even with several
            # Excel instances. Query only the running object table: binding a
            # filename with win32com.client.GetObject could open a closed file.
            moniker = pythoncom.CreateFileMoniker(ntpath.normpath(path))
            table = pythoncom.GetRunningObjectTable()
            if table.IsRunning(moniker) == 0:  # COM S_OK
                running = table.GetObject(moniker)
                document = Dispatch(running.QueryInterface(pythoncom.IID_IDispatch))
                app = document.Application

        if app is None:
            app = GetActiveObject(program)
        documents = getattr(app, collection)
        for index in range(1, documents.Count + 1):
            document = documents.Item(index)
            if _identity(document.FullName) == target:
                if document.ReadOnly:
                    raise AttachmentError(f"The open document is read-only: {path}")
                return document
    except (pythoncom.com_error, AttributeError) as error:
        raise AttachmentError(f"Could not inspect the running {program} session for {path}: {error}") from error
    raise AttachmentError(f"No matching document in the reachable {program} instance: {path}")


def attach_open_workbook(path):
    """Return the live Excel Workbook with this full path or Office HTTPS URL."""
    return _attach(path, "Excel.Application", "Workbooks")


def attach_open_presentation(path):
    """Return the live PowerPoint Presentation with this full path or Office HTTPS URL."""
    return _attach(path, "PowerPoint.Application", "Presentations")


def attach_open_document(path):
    """Return the editable Word Document whose FullName matches the supplied path."""
    return _attach(path, "Word.Application", "Documents")
