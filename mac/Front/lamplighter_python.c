// The plain Python inside the app. The service starts it for the programs that
// open files from outside, each behind a wall. Any program on the Mac can start
// it with any script, so it is given nothing: no right, and no name that macOS
// trusts with the app's files or keys.

#include "packed_python.h"

int main(int argc, char **argv) {
    char contents[PATH_MAX];
    if (find_contents(contents) != 0) return 1;
    PyConfig config;
    set_up_python(&config, contents, argc, argv, 1);
    stop_if_failed(&config, Py_InitializeFromConfig(&config));
    PyConfig_Clear(&config);
    return Py_RunMain();
}
