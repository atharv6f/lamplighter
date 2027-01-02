// The starts of a version that hasn't shown yet that it works.

#ifndef TRIAL_START_H
#define TRIAL_START_H

// Counts this start when it is a trial, and sets a time after which macOS ends
// it. It gives 1 when the service may start, and 0 when the version has used its
// starts up: the app is then opened, which puts the version before back.
int may_start(const char *contents);

#endif
