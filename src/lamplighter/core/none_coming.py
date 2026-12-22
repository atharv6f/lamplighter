"""Models being downloaded: what a caller that downloads none says about them."""


def none_coming() -> frozenset[str]:
    """Say no model is on its way, for a caller that downloads none."""
    return frozenset()
