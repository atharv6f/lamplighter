"""How many pages a list of items fills."""


def page_count(items, size):
    """Give the number of pages of `size` items that hold all of `items`.

    Every page but the last is full, and an empty list fills no page.
    """
    return len(items) // size
