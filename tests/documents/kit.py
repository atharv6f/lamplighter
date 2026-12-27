"""Short ways to look at the parts of a made-up document."""

from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.markdown_documents.reading import read_parts
from lamplighter.adapters.markdown_documents.runs import plain, saved_runs
from lamplighter.ports import ArtifactAt, JsonValue, PartDraft

FORM = MarkdownDocuments()


def drafts(text: str) -> tuple[PartDraft, ...]:
    """Give the parts the text makes."""
    parts = read_parts(text)
    assert isinstance(parts, tuple), parts
    return parts


def kinds(text: str) -> list[str]:
    """Give the kind of each part the text makes."""
    return [part.kind for part in drafts(text)]


def words_of(cells: JsonValue) -> list[str]:
    """Give the plain words of each place in a table's row."""
    assert isinstance(cells, list)
    return [plain(saved_runs(cell)) for cell in cells]


def whole(at: ArtifactAt) -> str:
    """Give the document as Markdown."""
    return FORM.written(at, FORM.scope(at, None))


def id_of(at: ArtifactAt, words: str) -> str:
    """Give the id of the one part whose label starts with these words."""
    (found,) = [
        part.part_id
        for part in at.parts
        if FORM.label(at, part.part_id).startswith(words)
    ]
    return found
