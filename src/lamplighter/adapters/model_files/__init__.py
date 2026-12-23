"""Finds the model files already on this Mac, whichever app downloaded them."""

from lamplighter.adapters.model_file_names import (
    is_beside,
    is_first,
    is_projector,
    named,
    parts_of,
)
from lamplighter.adapters.model_files.finder import (
    LM_STUDIO_FOLDERS,
    MODEL_FOLDERS,
    model_file,
    model_files,
    projector_of,
)
from lamplighter.adapters.model_files.gguf import is_draft, read_header

__all__ = [
    "LM_STUDIO_FOLDERS",
    "MODEL_FOLDERS",
    "is_beside",
    "is_draft",
    "is_first",
    "is_projector",
    "model_file",
    "model_files",
    "named",
    "parts_of",
    "projector_of",
    "read_header",
]
