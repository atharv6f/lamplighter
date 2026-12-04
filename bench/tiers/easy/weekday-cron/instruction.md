Write `crontab.txt`, a crontab in the format cron reads: each line five
time fields (minute, hour, day of month, month, day of week), then the
command `/usr/local/bin/backup-photos` with nothing after it. It must run
the command at 07:30 Monday to Friday and at 09:00 on Saturday, every
week of the year, once each time, and at no other time. Use as many lines
as you need. Blank lines and lines that start with `#` are allowed, but
no other kind of line, so no `@daily` and no variable settings.

The check reads the crontab as cron does, with names such as `mon` and
`jan` allowed, so any crontab that runs the command at exactly those
times passes.
