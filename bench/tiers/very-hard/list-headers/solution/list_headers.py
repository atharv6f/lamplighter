

# The List-* headers of RFC 2369 #

def _skip_comment(value, i, end):
    """Return the index after the comment that starts at I, or None if it never closes."""
    depth = 0
    while i < end:
        c = value[i]
        if c == '\\':
            i += 2
            continue
        if c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return None


def _split_items(value):
    """Split VALUE at the commas outside angle brackets and comments."""
    items, start, i, end = [], 0, 0, len(value)
    while i < end:
        c = value[i]
        if c == '(':
            after = _skip_comment(value, i, end)
            i = end if after is None else after
            continue
        if c == '<':
            close = value.find('>', i)
            i = end if close == -1 else close + 1
            continue
        if c == ',':
            items.append(value[start:i])
            start = i + 1
        i += 1
    items.append(value[start:])
    return items


def _read_item(item):
    """Return (urls, other_text, broken) for one item of a List-* header."""
    urls, other, i, end = [], [], 0, len(item)
    while i < end:
        c = item[i]
        if c.isspace():
            i += 1
        elif c == '(':
            after = _skip_comment(item, i, end)
            if after is None:
                return urls, other, True
            i = after
        elif c == '<':
            close = item.find('>', i)
            if close == -1:
                return urls, other, True
            urls.append(''.join(item[i + 1:close].split()))
            i = close + 1
        else:
            other.append(c)
            i += 1
    return urls, other, False


def _read_urls(value, defects):
    found = []
    for item in _split_items(value):
        urls, other, broken = _read_item(item)
        if not urls and not other and not broken:
            continue
        if broken or other or len(urls) != 1 or not urls[0]:
            defects.append(errors.InvalidHeaderDefect(
                'cannot read the List-* item {!r}'.format(item.strip())))
            continue
        found.append(urls[0])
    return tuple(found)


def _says_no(value):
    urls, other, broken = _read_item(value)
    return not urls and not broken and ''.join(other).lower() == 'no'


class ListHeader:

    """A List-* header of RFC 2369: a list of URLs in angle brackets."""

    max_count = None

    @classmethod
    def parse(cls, value, kwds):
        kwds['parse_tree'] = None
        if isinstance(value, str):
            kwds['decoded'] = value
            kwds['urls'] = _read_urls(value, kwds['defects'])
            return
        if not value:
            raise ValueError('a List-* header needs at least one URL')
        kwds['urls'] = tuple(value)
        kwds['decoded'] = ', '.join('<{}>'.format(url) for url in value)

    def init(self, *args, **kw):
        self._urls = kw.pop('urls')
        super().init(*args, **kw)

    @property
    def urls(self):
        return self._urls

    def _items(self):
        return ['<{}>'.format(url) for url in self._urls]

    def fold(self, *, policy):
        limit = policy.max_line_length or float('inf')
        lines, line = [], '{}: '.format(self.name)
        for number, item in enumerate(self._items()):
            if number == 0:
                line += item
            elif len(line) + 2 + len(item) <= limit:
                line += ', ' + item
            else:
                lines.append(line + ',')
                line = ' ' + item
        lines.append(line)
        return policy.linesep.join(lines) + policy.linesep


class ListPostHeader(ListHeader):

    """List-Post, which may say NO: posting to the list is not allowed."""

    @classmethod
    def parse(cls, value, kwds):
        if isinstance(value, str) and _says_no(value) or not isinstance(value, str) and not value:
            kwds['parse_tree'] = None
            kwds['decoded'] = value if isinstance(value, str) else 'NO'
            kwds['urls'] = ()
            kwds['posting_allowed'] = False
            return
        super().parse(value, kwds)
        kwds['posting_allowed'] = True

    def init(self, *args, **kw):
        self._posting_allowed = kw.pop('posting_allowed')
        super().init(*args, **kw)

    @property
    def posting_allowed(self):
        return self._posting_allowed

    def _items(self):
        return super()._items() if self._posting_allowed else ['NO']
