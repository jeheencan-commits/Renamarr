"""No-overwrite filesystem primitives. Unsupported platforms fail closed."""

from __future__ import annotations

import ctypes
import errno
import os
import sys
from pathlib import Path


def rename_noreplace(src: Path, dst: Path) -> None:
    """Atomically rename without replacing an existing destination."""
    src = Path(src)
    dst = Path(dst)
    if src.is_symlink():
        raise OSError(errno.ELOOP, "Symbolic links are not renamed", str(src))
    if src.stat(follow_symlinks=False).st_dev != dst.parent.stat().st_dev:
        raise OSError(errno.EXDEV, "Cross-filesystem renames are not permitted", str(src))

    if os.name == "nt":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        move = kernel32.MoveFileExW
        move.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
        move.restype = ctypes.c_int
        if move(str(src), str(dst), 0):
            return
        error = ctypes.get_last_error()
        if error in {80, 183}:
            raise FileExistsError(error, "Destination already exists", str(dst))
        raise ctypes.WinError(error, str(src))

    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux"):
        renameat2 = getattr(libc, "renameat2", None)
        if renameat2 is None:
            raise OSError(errno.ENOSYS, "Safe no-overwrite rename is unavailable", str(src))
        renameat2.argtypes = [
            ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint
        ]
        renameat2.restype = ctypes.c_int
        result = renameat2(-100, os.fsencode(src), -100, os.fsencode(dst), 1)
    elif sys.platform == "darwin":
        renamex_np = getattr(libc, "renamex_np", None)
        if renamex_np is None:
            raise OSError(errno.ENOSYS, "Safe no-overwrite rename is unavailable", str(src))
        renamex_np.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        renamex_np.restype = ctypes.c_int
        result = renamex_np(os.fsencode(src), os.fsencode(dst), 0x00000004)
    else:
        raise OSError(errno.ENOSYS, "Safe no-overwrite rename is unsupported on this OS", str(src))

    if result == 0:
        return
    error = ctypes.get_errno()
    if error == errno.EEXIST:
        raise FileExistsError(error, os.strerror(error), str(dst))
    if error in {errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP}:
        raise OSError(
            error,
            "This filesystem or kernel does not support a safe no-overwrite rename",
            str(src),
        )
    raise OSError(error, os.strerror(error), str(src), str(dst))


def mkdir_one(path: Path) -> bool:
    """Create one directory; return False when it already exists as a real directory."""
    path = Path(path)
    try:
        os.mkdir(path)
        return True
    except FileExistsError:
        if path.is_symlink() or not path.is_dir():
            raise
        return False


def rmdir_empty(path: Path) -> None:
    """Remove an empty directory only; non-empty directories are never deleted."""
    os.rmdir(Path(path))
