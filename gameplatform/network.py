"""联机对战用的连接。

两边通过 TCP 连在一起，每条消息是一行 JSON。收消息在后台线程里做，收到的放进队列，
界面有空时来取，不会因为等对方而卡住。一台电脑上开两个窗口时，加入的一方连 127.0.0.1 就行。
"""

import json
import queue
import socket
import threading

from .errors import NetworkError

DEFAULT_PORT = 5678
CLOSED = {"type": "closed"}     # 连接断了，放进队列里告诉界面


class Connection:
    def __init__(self, sock):
        self._sock = sock
        self._lock = threading.Lock()
        self._inbox = queue.Queue()
        self.closed = False
        threading.Thread(target=self._read, daemon=True).start()

    @classmethod
    def join(cls, address, port=DEFAULT_PORT, timeout=5):
        try:
            sock = socket.create_connection((address, port), timeout=timeout)
        except OSError as e:
            raise NetworkError("连不上 {}:{}（{}）。请确认对方已经建房，地址和端口没写错".format(address, port, _reason(e)))
        sock.settimeout(None)
        return cls(sock)

    def send(self, message):
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        with self._lock:            # 界面线程和别的地方可能同时发，一条消息要整行发完
            try:
                self._sock.sendall(data)
            except OSError:
                self._mark_closed()

    def receive(self, timeout=None):
        """取一条收到的消息，没有就等 timeout 秒，还没有返回 None。timeout 为 0 时不等"""
        try:
            return self._inbox.get(block=timeout != 0, timeout=timeout or None)
        except queue.Empty:
            return None

    def close(self):
        self.closed = True
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._sock.close()

    def _read(self):
        try:
            with self._sock.makefile("r", encoding="utf-8") as lines:
                for line in lines:
                    try:
                        message = json.loads(line)
                    except ValueError:
                        continue            # 不是本平台发来的东西，不理它
                    if isinstance(message, dict):
                        self._inbox.put(message)
        except (OSError, ValueError):
            pass
        self._mark_closed()

    def _mark_closed(self):
        if not self.closed:
            self.closed = True
            self._inbox.put(CLOSED)
        self._sock.close()


class Host:
    """建房的一方先在一个端口上等，等到一个人连进来就不再等别人"""

    def __init__(self, port=DEFAULT_PORT):
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self._server.bind(("", port))
            self._server.listen(1)
        except OSError as e:
            self._server.close()
            raise NetworkError("没法在端口 {} 上建房（{}），可能已经有别的程序在用，换一个端口试试".format(port, _reason(e)))
        self.port = self._server.getsockname()[1]

    def accept(self, timeout=0):
        """看有没有人连进来，有就返回连接。timeout 是最多等几秒，0 是看一眼就走，界面定时来看，不会卡住"""
        self._server.settimeout(timeout)
        try:
            sock, _ = self._server.accept()
        except (socket.timeout, BlockingIOError):
            return None
        except OSError as e:
            raise NetworkError("等待对方连接时出错（{}）".format(_reason(e)))
        sock.settimeout(None)
        self.close()
        return Connection(sock)

    def close(self):
        self._server.close()


def local_addresses():
    """本机的 IP 地址，建房以后告诉对方用哪个地址来连"""
    names = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            names.add(info[4][0])
    except OSError:
        pass
    names.discard("127.0.0.1")
    return sorted(names) or ["127.0.0.1"]


def _reason(error):
    if isinstance(error, socket.timeout):
        return "超时了"
    if isinstance(error, ConnectionRefusedError):
        return "对方没有在这个端口等"
    return error.strerror or str(error)
