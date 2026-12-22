"""Room for the open files a test run needs, whatever started it.

launchd starts a program with room for 256 open files, and so does a new
shell on macOS. The kill tests start the service again and again, each
time with its stores, logs and sockets open, and run out of room at 256:
tests fail when nothing is wrong. The run raises its own limit, as far as
the Mac allows, and everything it starts gets the same.
"""

import resource

# macOS refuses a limit above this for one program, whatever its hard
# limit says, and it is far more than a test run opens.
OPEN_FILES = 10240


def open_files_raised() -> None:
    """Raise the limit on open files to OPEN_FILES, or to the hard limit if lower.

    A limit already that high is left as it is.
    """
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    wanted = OPEN_FILES if hard == resource.RLIM_INFINITY else min(hard, OPEN_FILES)
    if soft == resource.RLIM_INFINITY or soft >= wanted:
        return
    resource.setrlimit(resource.RLIMIT_NOFILE, (wanted, hard))
