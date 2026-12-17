"""Mínimo de PySide6 falso, só para testar o Controller em máquinas sem Qt (ex.: CI sem GUI).

Só é instalado em sys.modules se o PySide6 real não puder ser importado.
"""
import sys
import types


class _Bound:
    def __init__(self):
        self.slots = []

    def connect(self, fn):
        self.slots.append(fn)

    def emit(self, *args):
        for fn in list(self.slots):
            fn(*args)


class Signal:
    def __init__(self, *types_):
        pass

    def __set_name__(self, owner, name):
        self.name = "_sig_" + name

    def __get__(self, obj, owner):
        if obj is None:
            return self
        if self.name not in obj.__dict__:
            obj.__dict__[self.name] = _Bound()
        return obj.__dict__[self.name]


class QObject:
    def __init__(self, *a, **k):
        pass


class QTimer(QObject):
    timeout = Signal()

    def setInterval(self, *_):
        pass

    def setSingleShot(self, *_):
        pass

    def start(self, *_):
        pass

    def stop(self):
        pass

    @staticmethod
    def singleShot(*_):
        pass


class _Enum:
    NormalExit = CrashExit = FailedToStart = Crashed = Timedout = NotRunning = Running = Starting = 0
    MergedChannels = 0


class QProcess(QObject):
    ExitStatus = ProcessError = ProcessState = ProcessChannelMode = _Enum

    @staticmethod
    def execute(*_):
        return 0


class QProcessEnvironment:
    @staticmethod
    def systemEnvironment():
        return QProcessEnvironment()

    def insert(self, *_):
        pass


def install():
    try:
        import PySide6.QtCore  # noqa: F401
        return False
    except ImportError:
        pass
    core = types.ModuleType("PySide6.QtCore")
    for cls in (Signal, QObject, QTimer, QProcess, QProcessEnvironment):
        setattr(core, cls.__name__, cls)
    pkg = types.ModuleType("PySide6")
    pkg.QtCore = core
    sys.modules["PySide6"] = pkg
    sys.modules["PySide6.QtCore"] = core
    return True
