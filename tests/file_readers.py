"""The readers of a file you add, for a test that opens no real PDF or workbook."""

from lamplighter.adapters import FakePdfReader, FakeWorkbookReader
from lamplighter.core.kept_file import FileReaders

FAKE_READERS = FileReaders(FakePdfReader(), FakeWorkbookReader())
