"""Workaround for CPython bug gh-160429 on Windows with Python 3.12.

When a client resets the connection, `_ProactorBasePipeTransport._call_connection_lost` can get
`ConnectionResetError` [WinError 10054] from `self._sock.shutdown()`. Python 3.12 then skips
`close()` and `server._detach()`: a traceback appears in the console, the socket stays open and
uvicorn can no longer shut down, because it waits for `server.wait_closed()` forever.

Python fixed the bug on 2026-11-05 only for 3.14 and 3.15 (https://github.com/python/cpython/issues/160429).
This module backports the same fix: a `ConnectionError` from `shutdown()` means the connection is
already gone, so it is ignored and the socket is closed anyway. The body is the Python 3.12 one with
only the `try/except` added. That is why the fix is applied only on Windows with Python 3.12, the only
version whose body was compared line by line; on any other version nothing is changed."""
import socket
import sys
from asyncio import proactor_events

ORIGINAL = proactor_events._ProactorBasePipeTransport._call_connection_lost


def _call_connection_lost(self, exc):
    if self._called_connection_lost:
        return
    try:
        self._protocol.connection_lost(exc)
    finally:
        if hasattr(self._sock, "shutdown") and self._sock.fileno() != -1:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except ConnectionError:     # the client already reset it: the connection is gone
                pass
        self._sock.close()
        self._sock = None
        server = self._server
        if server is not None:
            server._detach()
            self._server = None
        self._called_connection_lost = True


_call_connection_lost._fix_gh160429 = True


def apply() -> bool:
    """Applies the fix when needed. Returns True if the fix is active."""
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12):
        return False
    transport = proactor_events._ProactorBasePipeTransport
    if not getattr(transport._call_connection_lost, "_fix_gh160429", False):
        transport._call_connection_lost = _call_connection_lost
    return True
