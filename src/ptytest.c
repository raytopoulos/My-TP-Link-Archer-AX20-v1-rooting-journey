/* ptytest.c - does a daemon-context process get a working PTY on this box?
 * Allocates a pty the busybox way (open /dev/ptmx + TIOCSPTLCK/TIOCGPTN),
 * deliberately NOT calling grantpt() (the suspected dropbear failure point).
 * Forks a child that makes the slave its controlling tty and runs a command.
 * Build: arm-linux-gnueabi-gcc -static -march=armv7-a ptytest.c -o ptytest
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <fcntl.h>
#include <string.h>
#include <errno.h>
#include <sys/ioctl.h>
#include <sys/wait.h>
#include <termios.h>

int main(void) {
    /* mimic a daemon: drop any controlling terminal */
    setsid();

    int m = open("/dev/ptmx", O_RDWR | O_NOCTTY);
    if (m < 0) { printf("RESULT: open(/dev/ptmx) FAILED: %s\n", strerror(errno)); return 1; }

    int unlock = 0;
    if (ioctl(m, TIOCSPTLCK, &unlock) < 0)
        printf("WARN: TIOCSPTLCK failed: %s\n", strerror(errno));

    int ptn = -1;
    if (ioctl(m, TIOCGPTN, &ptn) < 0) { printf("RESULT: TIOCGPTN FAILED: %s\n", strerror(errno)); return 1; }

    char sname[64];
    snprintf(sname, sizeof(sname), "/dev/pts/%d", ptn);
    int s = open(sname, O_RDWR | O_NOCTTY);
    if (s < 0) { printf("RESULT: open(%s) FAILED: %s\n", sname, strerror(errno)); return 1; }
    printf("INFO: allocated master + slave %s\n", sname);

    pid_t pid = fork();
    if (pid == 0) {
        setsid();
        if (ioctl(s, TIOCSCTTY, 0) < 0) dprintf(2, "child: TIOCSCTTY failed: %s\n", strerror(errno));
        dup2(s, 0); dup2(s, 1); dup2(s, 2);
        if (s > 2) close(s);
        close(m);
        execl("/bin/sh", "sh", "-c", "echo CHILD_PTY_OK; echo tty=$(tty 2>/dev/null); id", (char*)0);
        dprintf(2, "child: exec failed: %s\n", strerror(errno));
        _exit(127);
    }
    close(s);
    usleep(400000);
    char buf[1024]; int total = 0, n;
    while (total < (int)sizeof(buf)-1 && (n = read(m, buf+total, sizeof(buf)-1-total)) > 0) {
        total += n;
        if (total > 0 && strstr(buf, "id=")) break;
    }
    buf[total>0?total:0] = 0;
    if (total > 0) printf("RESULT: PTY_WORKS <<%s>>\n", buf);
    else printf("RESULT: PTY_NO_OUTPUT (read n=%d err=%s)\n", n, strerror(errno));
    int st; waitpid(pid, &st, 0);
    return 0;
}
