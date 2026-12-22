"""What prepares and keeps an image, for a test that reads none back."""

from functools import partial

from lamplighter.adapters import FakeImagePreparer
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.core.kept_image import keep_image
from lamplighter.ports import MOST_PREPARED_BYTES

KEEP = partial(keep_image, FakeImagePreparer(), InMemoryBlobStore(MOST_PREPARED_BYTES))
