# SPDX-License-Identifier: EUPL-1.2
"""In-process network guard: makes every IP socket connection fail.

The release container runs stages with `--network none`. In development, OS isolation (user network
namespaces) is not available inside the container, so the runner starts each stage with this guard
installed before any stage code is imported. Unix-domain sockets stay allowed (local IPC only).
"""

import socket
from typing import Any

_INSTALLED = False


class NetworkBlocked(OSError):
    pass


def _is_ip(family: Any) -> bool:
    return family in (socket.AF_INET, socket.AF_INET6)


def install() -> None:
    global _INSTALLED
    if _INSTALLED:
        return
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_sendto = socket.socket.sendto

    def connect(self: socket.socket, address: Any) -> None:
        if _is_ip(self.family):
            raise NetworkBlocked("network access is disabled for pipeline stages")
        real_connect(self, address)

    def connect_ex(self: socket.socket, address: Any) -> int:
        if _is_ip(self.family):
            raise NetworkBlocked("network access is disabled for pipeline stages")
        return real_connect_ex(self, address)

    def sendto(self: socket.socket, *args: Any) -> int:
        if _is_ip(self.family):
            raise NetworkBlocked("network access is disabled for pipeline stages")
        return real_sendto(self, *args)  # type: ignore[arg-type]

    def getaddrinfo(*_args: Any, **_kwargs: Any) -> Any:
        raise NetworkBlocked("name resolution is disabled for pipeline stages")

    socket.socket.connect = connect  # type: ignore[method-assign,assignment]
    socket.socket.connect_ex = connect_ex  # type: ignore[method-assign,assignment]
    socket.socket.sendto = sendto  # type: ignore[method-assign,assignment]
    socket.getaddrinfo = getaddrinfo
    _INSTALLED = True


def installed() -> bool:
    return _INSTALLED
