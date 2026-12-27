"""Makes the text of a sheet from a file you added to a chat, and never touches it."""

import asyncio
from pathlib import PurePosixPath

from lamplighter.core.csv_tab import csv_tab
from lamplighter.core.sheet_from_file import SheetText, sheet_from_workbook
from lamplighter.ports import (
    AttachedFile,
    BlobStore,
    Failure,
    ReadWorkbook,
    WorkbookReader,
)

NO_TABLE = (
    "{name} holds no table that code can copy. Read it, and write the sheet yourself."
)


async def file_into_sheet(
    reader: WorkbookReader, blobs: BlobStore, file: AttachedFile
) -> SheetText | str | Failure:
    """Give the sheet of an Excel or CSV file, or the words for one with no table.

    The same file gives the same sheet each time.
    """
    if file.kind == "pdf":
        return NO_TABLE.format(name=file.name)
    # A CSV file is a text file, and its text has its letters sorted out already.
    data = await blobs.get(file.original if file.kind == "workbook" else file.text)
    if isinstance(data, Failure):
        return data
    name = file_title(file)
    if file.kind == "workbook":
        book = await reader.read(data)
        if isinstance(book, Failure):
            return book
    else:
        # A large file takes seconds, in which the service must do other things.
        tab = await asyncio.to_thread(csv_tab, name, data.decode())
        book = ReadWorkbook(() if tab is None else (tab,))
    made = await asyncio.to_thread(sheet_from_workbook, book, name)
    return made or NO_TABLE.format(name=file.name)


def file_title(file: AttachedFile) -> str:
    """Give the file's name without its ending."""
    return PurePosixPath(file.name).stem
