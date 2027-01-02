// What the two programs of the app's own Python share: where the app is, and a
// Python that takes nothing from the Mac it runs on.

#ifndef PACKED_PYTHON_H
#define PACKED_PYTHON_H

#include <Python.h>
#include <limits.h>

// Writes the path of the app's Contents folder. The program asking lies in
// Contents/Helpers. It gives 0, or -1 with a line on standard error.
int find_contents(char contents[PATH_MAX]);

// Writes `base`, a slash and `name`, and gives 0, or -1 when it doesn't fit.
int join_path(char path[PATH_MAX], const char *base, const char *name);

// Sets Python up before anything of it runs, with `argv` read as Python's own
// command line when `reads_arguments` isn't 0. `config` is then filled in and
// the caller's to clear. A Python that can't be set up ends the program.
void set_up_python(PyConfig *config, const char *contents, int argc, char **argv,
                   int reads_arguments);

// Ends the program with Python's own words when `status` is a failure.
void stop_if_failed(PyConfig *config, PyStatus status);

#endif
