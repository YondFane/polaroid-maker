/* Keep the main Mach-O inside Contents/MacOS so Cocoa receives Finder events. */
#include <dlfcn.h>
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int join(char *out, const char *base, const char *tail) {
    int size = snprintf(out, PATH_MAX, "%s/%s", base, tail);
    return size >= 0 && size < PATH_MAX;
}

int main(int argc, char **argv) {
    char executable[PATH_MAX], resolved[PATH_MAX], resources[PATH_MAX];
    char home[PATH_MAX], library[PATH_MAX], python[PATH_MAX], main_py[PATH_MAX];
    char tcl[PATH_MAX], tk[PATH_MAX];
    uint32_t capacity = sizeof(executable);
    if (_NSGetExecutablePath(executable, &capacity) ||
        !realpath(executable, resolved) ||
        !join(resources, dirname(resolved), "../Resources") ||
        !join(home, resources, "runtime") ||
        !join(library, home, "lib/libpython3.12.dylib") ||
        !join(python, home, "bin/python3.12") ||
        !join(main_py, resources, "app/main.py") ||
        !join(tcl, home, "lib/tcl9.0") || !join(tk, home, "lib/tk9.0")) {
        fputs("Cannot locate the application runtime.\n", stderr);
        return 1;
    }
    setenv("PYTHONHOME", home, 1);
    unsetenv("PYTHONPATH");
    unsetenv("PYTHONSAFEPATH");
    setenv("TCL_LIBRARY", tcl, 1);
    setenv("TK_LIBRARY", tk, 1);
    void *runtime = dlopen(library, RTLD_NOW | RTLD_GLOBAL);
    if (!runtime) { fprintf(stderr, "%s\n", dlerror()); return 1; }
    int (*run)(int,char **) = (int (*)(int,char **))dlsym(runtime, "Py_BytesMain");
    if (!run) { fprintf(stderr, "%s\n", dlerror()); return 1; }
    char **args = calloc((size_t)argc + 5, sizeof(*args));
    if (!args) return 1;
    int n = 0;
    args[n++] = python;
    args[n++] = "-s";
    args[n++] = "-B";
    args[n++] = main_py;
    for (int i = 1; i < argc; ++i)
        if (strncmp(argv[i], "-psn_", 5) != 0) args[n++] = argv[i];
    int status = run(n, args);
    free(args);
    return status;
}
