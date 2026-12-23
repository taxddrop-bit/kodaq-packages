/* Carregador do Kodaq: o Android não tem /usr/bin nem /bin, então os
 * scripts "#!/usr/bin/env ..." são redirecionados para o prefixo do app.
 * Só usa a pilha: pode ser chamado depois de vfork. */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/syscall.h>
#include <unistd.h>

#ifndef KODAQ_PREFIX
#define KODAQ_PREFIX "/data/data/dev.kodaq/files/usr"
#endif

static int real_execve(const char *p, char *const a[], char *const e[]) {
    return syscall(SYS_execve, p, a, e);
}

static const char *redirect(const char *path, char *buf, size_t n) {
    const char *name = NULL;
    if (!strncmp(path, "/usr/bin/", 9)) name = path + 9;
    else if (!strncmp(path, "/bin/", 5)) name = path + 5;
    if (!name) return path;
    int len = snprintf(buf, n, "%s/bin/%s", KODAQ_PREFIX, name);
    return len > 0 && (size_t)len < n ? buf : path;
}

int execve(const char *path, char *const argv[], char *const envp[]) {
    char target[4096], interp_buf[4096], head[256];
    path = redirect(path, target, sizeof target);
    /* sem permissão de execução: o kernel devolve o erro correto */
    if (syscall(SYS_faccessat, AT_FDCWD, path, X_OK) != 0)
        return real_execve(path, argv, envp);
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return real_execve(path, argv, envp);
    ssize_t n = read(fd, head, sizeof head - 1);
    close(fd);
    if (n < 3 || head[0] != '#' || head[1] != '!')
        return real_execve(path, argv, envp);
    head[n] = 0;
    head[strcspn(head, "\n")] = 0;
    char *interp = head + 2 + strspn(head + 2, " \t");
    char *arg = interp + strcspn(interp, " \t");
    if (*arg) {
        *arg++ = 0;
        arg += strspn(arg, " \t");
    }
    if (!*interp) return real_execve(path, argv, envp);
    const char *run = redirect(interp, interp_buf, sizeof interp_buf);

    int argc = 0;
    while (argv && argv[argc]) argc++;
    if (argc > 4096) { errno = E2BIG; return -1; }
    char *next[argc + 3];
    int i = 0;
    next[i++] = (char *)run;
    if (*arg) next[i++] = arg;
    next[i++] = (char *)path;
    for (int j = 1; j < argc; j++) next[i++] = argv[j];
    next[i] = NULL;
    return real_execve(run, next, envp);
}
