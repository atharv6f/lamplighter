# Moving to version 3

Version 3 reads `app.toml` instead of `app.yaml`. Every setting keeps its
section and its value, except for these changes.

1. `server.host` is now `server.address`.
2. The `cache` section is now called `storage`.
3. Times are in seconds, not milliseconds. Every key that ends in `_ms`
   ends in `_seconds` instead, and its value is divided by 1000. A whole
   number of seconds is written as an integer, such as `60`, and any other
   as a decimal, such as `2.5`.
4. These settings are gone: `server.legacy_mode`, `ui.splash_screen` and
   `log.rotate_ms`. Leave them out.
5. `version` is now `3`.
