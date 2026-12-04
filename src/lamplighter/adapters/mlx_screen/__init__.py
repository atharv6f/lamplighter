"""The screen on `mlx_lm.server`: a small trained model on this Mac that scores text."""

from lamplighter.adapters.mlx_screen.client import MlxScreen, ScreenServerSpec
from lamplighter.adapters.mlx_screen.owner import runs_from

__all__ = ["MlxScreen", "ScreenServerSpec", "runs_from"]
