"""The readers of a file you add, for a test that opens no real PDF or Office file."""

from lamplighter.adapters import FakePdfReader, FakeWordReader, FakeWorkbookReader
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.core.kept_file import FileReaders

FAKE_READERS = FileReaders(
    FakePdfReader(), FakeWorkbookReader(), FakeWordReader(), MarkdownDocuments()
)
