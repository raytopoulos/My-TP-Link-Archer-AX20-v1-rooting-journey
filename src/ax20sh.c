/* ax20sh.c - network terminal server for the AX20.
 * busybox /bin/login is broken on this firmware (rejects even freshly-set
 * passwords), so we authenticate OURSELVES against /etc/shadow with crypt(),
 * then run a real interactive /bin/sh on a pty allocated the busybox way
 * (open /dev/ptmx + TIOCSPTLCK/TIOCGPTN, no grantpt) which works here.
 *
 * Build: zig cc -target arm-linux-musleabi -mcpu=cortex_a7 -O2 ax20sh.c -o ax20sh
 * Run:   ax20sh [port]          (default 2323; forks per connection)
 * Connect: PuTTY "Raw" mode or `nc <router> 2323`; enter the root password.
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <fcntl.h>
#include <string.h>
#include <errno.h>
#include <signal.h>
#include <crypt.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <netinet/in.h>
#include <poll.h>

static int read_line(int fd, char *buf, int max) {
    int i = 0; char c;
    for (;;) {
        int n = read(fd, &c, 1);
        if (n <= 0) return -1;
        if (c == '\r' || c == '\n') { if (i == 0) continue; break; }
        if (c == 8 || c == 127) { if (i > 0) i--; continue; }   /* backspace */
        if (i < max - 1) buf[i++] = c;
    }
    buf[i] = 0; return i;
}

static int get_root_hash(char *out, int max) {
    FILE *f = fopen("/etc/shadow", "r");
    if (!f) return -1;
    char line[512];
    while (fgets(line, sizeof(line), f)) {
        if (strncmp(line, "root:", 5) == 0) {
            char *p = line + 5, *e = strchr(p, ':');
            if (!e) break;
            int len = e - p; if (len >= max) len = max - 1;
            memcpy(out, p, len); out[len] = 0; fclose(f); return 0;
        }
    }
    fclose(f); return -1;
}

static int authok(int cfd) {
    char hash[256];
    if (get_root_hash(hash, sizeof(hash)) < 0) return 0;
    if (strlen(hash) < 3) return 0;                 /* refuse empty/locked */
    for (int t = 0; t < 3; t++) {
        const char *pr = "AX20 root password: ";
        write(cfd, pr, strlen(pr));
        char pw[256];
        if (read_line(cfd, pw, sizeof(pw)) < 0) return 0;
        char *c = crypt(pw, hash);
        memset(pw, 0, sizeof(pw));
        if (c && strcmp(c, hash) == 0) { write(cfd, "\r\n", 2); return 1; }
        const char *bad = "\r\naccess denied\r\n";
        write(cfd, bad, strlen(bad));
    }
    return 0;
}

static int open_pty(int *master, char *sname, int snlen) {
    int m = open("/dev/ptmx", O_RDWR | O_NOCTTY);
    if (m < 0) return -1;
    int u = 0; ioctl(m, TIOCSPTLCK, &u);
    int ptn = -1; if (ioctl(m, TIOCGPTN, &ptn) < 0) { close(m); return -1; }
    snprintf(sname, snlen, "/dev/pts/%d", ptn);
    *master = m; return 0;
}

static void handle(int cfd) {
    if (!authok(cfd)) { close(cfd); return; }
    int master; char sname[64];
    if (open_pty(&master, sname, sizeof(sname)) < 0) { close(cfd); return; }
    pid_t pid = fork();
    if (pid == 0) {
        close(master); close(cfd);
        setsid();
        int s = open(sname, O_RDWR);
        if (s < 0) _exit(1);
        ioctl(s, TIOCSCTTY, 0);
        dup2(s, 0); dup2(s, 1); dup2(s, 2);
        if (s > 2) close(s);
        setenv("TERM", "vt100", 1);
        setenv("HOME", "/root", 1);
        chdir("/root");
        execl("/bin/ash", "-ash", (char*)0);
        execl("/bin/sh", "-sh", (char*)0);
        _exit(127);
    }
    struct pollfd p[2];
    p[0].fd = cfd; p[0].events = POLLIN;
    p[1].fd = master; p[1].events = POLLIN;
    char buf[4096];
    for (;;) {
        if (poll(p, 2, -1) < 0) { if (errno == EINTR) continue; break; }
        if (p[0].revents & POLLIN) { int n = read(cfd, buf, sizeof(buf)); if (n <= 0) break; if (write(master, buf, n) < 0) break; }
        if (p[1].revents & POLLIN) { int n = read(master, buf, sizeof(buf)); if (n <= 0) break; if (write(cfd, buf, n) < 0) break; }
        if ((p[0].revents | p[1].revents) & (POLLHUP | POLLERR)) break;
    }
    close(master); close(cfd); kill(pid, SIGHUP);
}

int main(int argc, char **argv) {
    int port = (argc > 1) ? atoi(argv[1]) : 2323;
    signal(SIGCHLD, SIG_IGN); signal(SIGPIPE, SIG_IGN);
    int ls = socket(AF_INET, SOCK_STREAM, 0);
    int one = 1; setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    struct sockaddr_in a; memset(&a, 0, sizeof(a));
    a.sin_family = AF_INET; a.sin_addr.s_addr = INADDR_ANY; a.sin_port = htons(port);
    if (bind(ls, (struct sockaddr*)&a, sizeof(a)) < 0) { perror("bind"); return 1; }
    if (listen(ls, 4) < 0) { perror("listen"); return 1; }
    for (;;) {
        int cfd = accept(ls, 0, 0);
        if (cfd < 0) { if (errno == EINTR) continue; break; }
        pid_t pid = fork();
        if (pid == 0) { close(ls); handle(cfd); _exit(0); }
        close(cfd);
    }
    return 0;
}
