"""Interactive secret input shared by the hosted helper and Django commands."""
import os
import sys
import warnings
from contextlib import contextmanager
from getpass import GetPassWarning, getpass

from django.core.management.base import CommandError


@contextmanager
def _windows_no_echo():
    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = wintypes.HANDLE(msvcrt.get_osfhandle(sys.stdin.fileno()))
    original = wintypes.DWORD()
    if not kernel.GetConsoleMode(handle, ctypes.byref(original)):
        raise ctypes.WinError(ctypes.get_last_error())
    # Use Windows console line editing and CRLF handling, without echo.
    processed, line, echo = 0x01, 0x02, 0x04
    mode = (original.value | processed | line) & ~echo
    try:
        if not kernel.SetConsoleMode(handle, wintypes.DWORD(mode)):
            raise ctypes.WinError(ctypes.get_last_error())
        yield
    finally:
        if not kernel.SetConsoleMode(handle, original):
            raise ctypes.WinError(ctypes.get_last_error())


def hidden_input(prompt):
    if not sys.stdin.isatty():
        raise CommandError("Use an interactive terminal. Redirected secret input is disabled.")
    try:
        if os.name == "nt":
            # Avoid mixing getwch() with the buffered input used for YES.
            with _windows_no_echo():
                print(prompt, end="", file=sys.stderr, flush=True)
                try:
                    value = sys.stdin.readline().rstrip("\r\n")
                finally:
                    print(file=sys.stderr, flush=True)
        else:
            with warnings.catch_warnings():
                warnings.simplefilter("error", GetPassWarning)
                value = getpass(prompt)
    except (EOFError, KeyboardInterrupt):
        raise CommandError("Private input cancelled.") from None
    except (GetPassWarning, OSError, ValueError):
        raise CommandError("Hidden input unavailable. Use a PowerShell terminal, not the debug console.") from None
    if not value or any(ch in value for ch in ("\x03", "\x1a", "\x04")):
        raise CommandError("Private input cancelled.")
    return value
