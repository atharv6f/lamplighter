"""Finds the model files already on this Mac, whichever app downloaded them."""

from lamplighter.adapters.model_files.file_names import is_first, named, parts_of
from lamplighter.adapters.model_files.finder import (
    LM_STUDIO_FOLDERS,
    MODEL_FOLDERS,
    model_file,
    model_files,
)

__all__ = [
    "LM_STUDIO_FOLDERS",
    "MODEL_FOLDERS",
    "is_first",
    "model_file",
    "model_files",
    "named",
    "parts_of",
]
