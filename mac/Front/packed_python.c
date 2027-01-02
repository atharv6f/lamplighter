// Finds the app a program lies in, and sets up the Python packed inside it.

#include "packed_python.h"

#include <stdlib.h>
#include <string.h>

#ifdef __APPLE__
#include <mach-o/dyld.h>

static int own_path(char path[PATH_MAX]) {
    char given[PATH_MAX];
    uint32_t size = sizeof given;
    if (_NSGetExecutablePath(given, &size) != 0) return -1;
    return realpath(given, path) == NULL ? -1 : 0;
}
#else
// Lamplighter runs on a Mac only. The tests build these programs on Linux too.
static int own_path(char path[PATH_MAX]) {
    return realpath("/proc/self/exe", path) == NULL ? -1 : 0;
}
#endif

int join_path(char path[PATH_MAX], const char *base, const char *name) {
    int length = snprintf(path, PATH_MAX, "%s/%s", base, name);
    return length < 0 || length >= PATH_MAX ? -1 : 0;
}

int find_contents(char contents[PATH_MAX]) {
    if (own_path(contents) == 0) {
        // The program's own name goes, then the Helpers folder's.
        for (int level = 0; level < 2; level++) {
            char *slash = strrchr(contents, '/');
            if (slash != NULL) *slash = '\0';
        }
        return 0;
    }
    fprintf(stderr, "Lamplighter could not find its own app.\n");
    return -1;
}

void stop_if_failed(PyConfig *config, PyStatus status) {
    if (!PyStatus_Exception(status)) return;
    PyConfig_Clear(config);
    Py_ExitStatusException(status);
}

static void set_path(PyConfig *config, wchar_t **place, const char *contents,
                     const char *name) {
    char path[PATH_MAX];
    if (join_path(path, contents, name) != 0) {
        stop_if_failed(config, PyStatus_Error("the app's path is too long"));
    }
    stop_if_failed(config, PyConfig_SetBytesString(config, place, path));
}

void set_up_python(PyConfig *config, const char *contents, int argc, char **argv,
                   int reads_arguments) {
    PyPreConfig early;
    // Isolated: no variable of the shell's, no folder it was started in and no
    // package of the user's own can put code into it.
    PyPreConfig_InitIsolatedConfig(&early);
    // macOS starts an agent with no language set, and text is UTF-8 all the same.
    early.utf8_mode = 1;
    PyStatus status = Py_PreInitialize(&early);
    if (PyStatus_Exception(status)) Py_ExitStatusException(status);

    PyConfig_InitIsolatedConfig(config);
    // A Python of its own has these two, and one inside a program has not:
    // a broken pipe is an error to handle, and the streams take UTF-8.
    config->install_signal_handlers = 1;
    config->configure_c_stdio = 1;
    // A file written inside the app would break its signature.
    config->write_bytecode = 0;
    config->parse_argv = reads_arguments;
    stop_if_failed(config, PyConfig_SetBytesArgv(config, argc, argv));
    set_path(config, &config->home, contents, "Resources/service/python");
    set_path(config, &config->executable, contents, "Helpers/lamplighter-python");
}
