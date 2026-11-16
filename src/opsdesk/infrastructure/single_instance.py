import getpass
import hashlib
import os

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def default_server_name():
    identity = "|".join(
        (
            getpass.getuser(),
            os.environ.get("SESSIONNAME", "default"),
        )
    )
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    return f"OpsDesk-{digest}"


class SingleInstance(QObject):
    activation_requested = Signal()

    def __init__(self, server_name=None, parent=None):
        super().__init__(parent)
        self.server_name = server_name or default_server_name()
        self.server = None
        self._clients = set()
        self._owns_server = False

    def acquire(self):
        if self._notify_existing():
            return False

        QLocalServer.removeServer(self.server_name)
        self.server = QLocalServer(self)
        self.server.newConnection.connect(self._accept_connections)
        if self.server.listen(self.server_name):
            self._owns_server = True
            return True

        if self._notify_existing():
            self.server.deleteLater()
            self.server = None
            return False

        error = self.server.errorString()
        self.server.deleteLater()
        self.server = None
        raise RuntimeError(
            f"No fue posible reservar la instancia de OpsDesk: {error}"
        )

    def _notify_existing(self):
        socket = QLocalSocket()
        socket.connectToServer(self.server_name)
        if not socket.waitForConnected(250):
            socket.abort()
            return False
        socket.write(b"activate")
        socket.flush()
        socket.waitForBytesWritten(500)
        socket.waitForReadyRead(500)
        socket.disconnectFromServer()
        return True

    def _accept_connections(self):
        while self.server and self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            self._clients.add(socket)
            socket.readyRead.connect(
                lambda current=socket: self._read_request(current)
            )
            socket.disconnected.connect(
                lambda current=socket: self._discard_client(current)
            )
            if socket.bytesAvailable():
                self._read_request(socket)

    def _read_request(self, socket):
        if bytes(socket.readAll()).strip() == b"activate":
            self.activation_requested.emit()
            socket.write(b"ok")
            socket.flush()
        socket.disconnectFromServer()

    def _discard_client(self, socket):
        if bytes(socket.readAll()).strip() == b"activate":
            self.activation_requested.emit()
        self._clients.discard(socket)
        socket.deleteLater()

    def close(self):
        for socket in tuple(self._clients):
            socket.abort()
            socket.deleteLater()
        self._clients.clear()
        if self.server:
            self.server.close()
            self.server.deleteLater()
            self.server = None
        if self._owns_server:
            QLocalServer.removeServer(self.server_name)
            self._owns_server = False
