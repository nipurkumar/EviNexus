"""Linux syscall allowlist for the parser after its trusted imports finish."""

import ctypes
import errno
import os
import resource
import signal
import sys

from .profile import OUTPUT_LIMIT


class SandboxUnavailable(RuntimeError):
    """The configured kernel could not establish the required boundary."""


class Argument(ctypes.Structure):
    _fields_ = [
        ("index", ctypes.c_uint),
        ("op", ctypes.c_int),
        ("a", ctypes.c_uint64),
        ("b", ctypes.c_uint64),
    ]


def install(parent_pid=None):
    if sys.platform != "linux":
        raise SandboxUnavailable("Linux seccomp is required")
    if parent_pid is not None:
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(1, signal.SIGKILL, 0, 0, 0) or os.getppid() != parent_pid:
            raise SandboxUnavailable("Could not bind parser lifetime to supervisor")
    for kind, limit in (
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_CPU, 20),
        (resource.RLIMIT_AS, 384 * 1024 * 1024),
        (resource.RLIMIT_FSIZE, OUTPUT_LIMIT),
    ):
        _, hard = resource.getrlimit(kind)
        limit = min(limit, hard) if hard != resource.RLIM_INFINITY else limit
        resource.setrlimit(kind, (limit, limit))
    try:
        lib = ctypes.CDLL("libseccomp.so.2")
    except OSError as error:
        raise SandboxUnavailable("libseccomp is required") from error
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_rule_add_array.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.c_uint,
        ctypes.POINTER(Argument),
    ]
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    allow = 0x7FFF0000
    deny = 0x00050000 | errno.EPERM
    eq, masked_eq = 4, 7
    ctx = lib.seccomp_init(deny)
    if not ctx:
        raise SandboxUnavailable("Could not initialize seccomp")

    def permit(name, *checks):
        number = lib.seccomp_syscall_resolve_name(name.encode())
        if number < 0:
            raise SandboxUnavailable(f"Unsupported syscall rule: {name}")
        rules = (Argument * len(checks))(*checks)
        if lib.seccomp_rule_add_array(ctx, allow, number, len(checks), rules):
            raise SandboxUnavailable(f"Could not install syscall rule: {name}")

    try:
        for name in ("read", "lseek", "pread64", "fstat"):
            permit(name, Argument(0, eq, 0, 0))
        permit("write", Argument(0, eq, 1, 0))
        for name in (
            "brk",
            "munmap",
            "madvise",
            "mremap",
            "futex",
            "clock_gettime",
            "rt_sigreturn",
            "rt_sigprocmask",
            "exit",
            "exit_group",
            "close",
        ):
            permit(name)
        permit("mmap", Argument(2, masked_eq, 0x4, 0), Argument(3, masked_eq, 0x20, 0x20))
        permit("mprotect", Argument(2, masked_eq, 0x4, 0))
        # libseccomp sets no_new_privs by default before installing this irreversible filter.
        if lib.seccomp_load(ctx):
            raise SandboxUnavailable("Kernel rejected the seccomp filter")
    finally:
        lib.seccomp_release(ctx)
