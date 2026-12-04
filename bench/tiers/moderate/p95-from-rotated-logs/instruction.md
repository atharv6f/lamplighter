Users say the photo service was slow between 09:00 and 10:00 New York
time on 14 July 2026. `logs/` holds the service's access log, rotated:
`access.log` is the newest, then `access.log.1`, and the older ones are
gzipped. Each line is one request: its time in UTC, the method, the path
with any query string, the status, and how long it took, such as
`2026-07-14T13:45:06.021Z GET /api/photos?q=beach 200 83ms`.

Write `p95.csv` with the header `endpoint,requests,p95_ms` and one row per
endpoint that had a request in that hour, from 09:00 up to but not
including 10:00 New York time. An endpoint is the method and the path
without its query string, such as `GET /api/photos`. `requests` is how
many of its requests in the hour have a time, and `p95_ms` is their 95th
percentile time in milliseconds by the nearest-rank method: sort the
times from least to most, and take the one at position ceil(0.95 × n),
counting from 1. A line whose time is `-` counts for nothing. Sort the
rows by endpoint in byte order.
