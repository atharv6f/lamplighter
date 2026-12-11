"""The sizes a client of the owner link must keep to, given in `link.hello`.

They are the contract's examples taken as first values, not measured ones.
"""

# The longest line, in bytes, either side may send.
FRAME_BYTES = 1_048_576
# The most records a list gives in one page.
PAGE = 200
# The longest text, in characters, sent whole. A longer one is cut.
TEXT_CHARS = 16_000
