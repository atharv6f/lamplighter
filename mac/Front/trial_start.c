// Counts the starts of a new version, before Python is loaded.
//
// A new version may be broken in any part, Python too, so what stops it is here
// and needs nothing else. The files it reads are in
// ~/Library/Application Support/Lamplighter and hold plain numbers:
//
//   accepted   the version that last worked, by its build number
//   trial      the version on trial and how many starts it has had
//   failed     the version that used its starts up
//
// The service writes `accepted` once it works, and only then is a version kept.

#include "trial_start.h"

#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#ifndef BUILD_NUMBER
#error "BUILD_NUMBER is the version's own number, given when the app is built"
#endif

#define STARTS 3
// A start has this long to show that it works. Python ends the wait itself.
#ifndef SECONDS
#define SECONDS 120
#endif
#define FOLDER "Library/Application Support/Lamplighter"

static int file_path(char path[PATH_MAX], const char *name) {
    const char *home = getenv("HOME");
    if (home == NULL) return -1;
    int length = snprintf(path, PATH_MAX, "%s/" FOLDER "/%s", home, name);
    return length < 0 || length >= PATH_MAX ? -1 : 0;
}

// Reads up to two whole numbers, and gives how many it found.
static int read_numbers(const char *name, int numbers[2]) {
    char path[PATH_MAX];
    if (file_path(path, name) != 0) return 0;
    FILE *file = fopen(path, "r");
    if (file == NULL) return 0;
    int found = fscanf(file, "%d %d", &numbers[0], &numbers[1]);
    fclose(file);
    return found < 0 ? 0 : found;
}

// Writes the numbers so that a power cut leaves the old file or the new one.
static int write_numbers(const char *name, const char *text) {
    char path[PATH_MAX], fresh[PATH_MAX];
    char fresh_name[32];
    snprintf(fresh_name, sizeof fresh_name, "%s.new", name);
    if (file_path(path, name) != 0 || file_path(fresh, fresh_name) != 0) return -1;
    int file = open(fresh, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0600);
    if (file < 0) return -1;
    size_t length = strlen(text);
    int written = write(file, text, length) == (ssize_t)length && fsync(file) == 0;
    if (close(file) != 0 || !written) return -1;
    return rename(fresh, path);
}

// Opens the app in a program of its own and waits for that, because its exit
// must not become ours: macOS would start us again after one that isn't 0.
static void open_app(const char *contents) {
    char app[PATH_MAX];
    snprintf(app, sizeof app, "%s", contents);
    char *slash = strrchr(app, '/');
    if (slash != NULL) *slash = '\0';
    pid_t opener = fork();
    if (opener < 0) perror("fork");
    if (opener == 0) {
        execl("/usr/bin/open", "open", "-g", app, (char *)NULL);
        _exit(1);
    }
    if (opener > 0) waitpid(opener, NULL, 0);
}

int may_start(const char *contents) {
    int accepted[2] = {0, 0}, trial[2] = {0, 0};
    // No version worked before, so there is none to go back to, and an older
    // one than the last that worked is for the service to refuse in words.
    if (read_numbers("accepted", accepted) < 1 || accepted[0] >= BUILD_NUMBER) return 1;
    if (read_numbers("trial", trial) < 2 || trial[0] != BUILD_NUMBER) trial[1] = 0;
    char text[32];
    if (trial[1] >= STARTS) {
        snprintf(text, sizeof text, "%d\n", BUILD_NUMBER);
        if (write_numbers("failed", text) != 0) perror("failed");
        fprintf(stderr, "Version %d did not start %d times.\n", BUILD_NUMBER, STARTS);
        open_app(contents);
        return 0;
    }
    snprintf(text, sizeof text, "%d %d\n", BUILD_NUMBER, trial[1] + 1);
    // A start that can't be counted could go on for ever, so it is none.
    if (write_numbers("trial", text) != 0) {
        perror("trial");
        return 0;
    }
    alarm(SECONDS);
    return 1;
}
