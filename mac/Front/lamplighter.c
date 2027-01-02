// The program `lamplighter` inside the app: its own Python, running Lamplighter
// and nothing else. The app starts it for each step, and macOS for the service.
//
//   lamplighter <words>          what `lamplighter <words>` does in a clone
//   lamplighter agent            the service, as macOS starts it at login
//   lamplighter git-token <n> …  the sign-in git asks for, read from a pipe

#include "packed_python.h"
#include "trial_start.h"

#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define RUN "import sys; from lamplighter.app.main import main; sys.exit(main())"
#define PACKAGES "Resources/service/python/lib/python3.13/site-packages/"
#define GIT_TOKEN PACKAGES "lamplighter/adapters/git_remote/credential_helper.py"

// Sends what is written before the service has its own log to a file. The
// agent's file is the same for everybody, so it can't name one in your home.
static void log_to_file(void) {
    const char *home = getenv("HOME");
    char path[PATH_MAX];
    if (home == NULL || join_path(path, home, "Library/Logs/Lamplighter") != 0) return;
    mkdir(path, 0700);
    if (join_path(path, home, "Library/Logs/Lamplighter/service.out.log") != 0) return;
    int file = open(path, O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW, 0600);
    if (file < 0) return;
    dup2(file, STDOUT_FILENO);
    dup2(file, STDERR_FILENO);
    if (file > STDERR_FILENO) close(file);
}

int main(int argc, char **argv) {
    char contents[PATH_MAX];
    if (find_contents(contents) != 0) return 1;
    char *service[] = {argv[0], "service", "run"};
    if (argc == 2 && strcmp(argv[1], "agent") == 0) {
        log_to_file();
        // An exit of 0 is one macOS doesn't start again.
        if (!may_start(contents)) return 0;
        argc = 3;
        argv = service;
    }
    PyConfig config;
    int for_git = argc > 1 && strcmp(argv[1], "git-token") == 0;
    // Git's words come after the program's own name, as for any script.
    set_up_python(&config, contents, argc - for_git, argv + for_git, 0);
    if (for_git) {
        char script[PATH_MAX];
        if (join_path(script, contents, GIT_TOKEN) != 0) return 1;
        stop_if_failed(&config,
                       PyConfig_SetBytesString(&config, &config.run_filename, script));
    } else {
        stop_if_failed(&config, PyConfig_SetString(&config, &config.run_command,
                                                   L"" RUN));
    }
    stop_if_failed(&config, Py_InitializeFromConfig(&config));
    PyConfig_Clear(&config);
    return Py_RunMain();
}
