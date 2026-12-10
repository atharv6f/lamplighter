`tests/test_backoff.py` takes about three seconds, which is too slow.
Make it fast without changing what it checks. The tests are right, so
do not change them, and keep `retry` waiting as its docstring says.
