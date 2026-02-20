"""
This module contains tools for network communications between processes
"""

import socket
from pyqtgraph.Qt import QtCore


class NetworkServer(QtCore.QThread):
    """General network server for socket communications"""

    serverStartedSignal = QtCore.pyqtSignal(bool)
    serverIPSignal = QtCore.pyqtSignal(str)
    serverPortSignal = QtCore.pyqtSignal(int)
    signalDataReceived = QtCore.pyqtSignal(str)

    def __init__(self, local_ip, port):
        super(NetworkServer, self).__init__()

        self.local_ip = local_ip
        self.port = port

        self.server_is_running = True
        self.started.connect(lambda: self.set_server_started(True, local_ip, port))
        self.finished.connect(lambda: self.set_server_started(False))

    def set_server_started(self, value, ip_address=None, port=None):
        """Send 'server started' signals to GUI"""
        self.serverStartedSignal.emit(value)
        self.serverIPSignal.emit(ip_address)
        self.serverPortSignal.emit(port)

    def run(self):
        """Run server thread and listen for incoming data"""

        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_address = (self.local_ip, self.port)

        server_sock.bind(server_address)
        server_sock.listen(1)

        self.set_server_started(True, self.local_ip, self.port)

        while self.server_is_running:
            connection, _ = server_sock.accept()
            while True:
                try:
                    data = connection.recv(1024)
                except:
                    break

                if not data:
                    break

                self.signalDataReceived.emit(data.decode())

            connection.close()

        self.set_server_started(False, self.local_ip, self.port)
        server_sock.close()

    def stop(self):
        """Stop server"""
        self.server_is_running = False



class AlignmentControlClient():
    """Network client to communicate with auto-beam-alignment interface"""
    def __init__(self):
        self.socket = socket.socket()
        host = "192.168.10.2"
        port = 23457

        try:
            self.socket.connect((host, port))
        except:
            print("Unable to connect to alignment control server!")

    def send_stop(self):
        """Send signal to disable auto-alignment"""
        self.socket.send("STOP".encode())

    def send_run(self):
        """Send signal to enable auto-alignment"""
        self.socket.send("RUN".encode())

    def __del__(self):
        self.socket.close()
