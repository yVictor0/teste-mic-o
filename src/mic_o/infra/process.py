"""Execução assíncrona de comandos com QProcess (nunca bloqueia a UI)."""
from __future__ import annotations

from PySide6.QtCore import QProcess, QProcessEnvironment, QTimer

_live_procs: set = set()   # mantém referência até o processo terminar


def run_cmd(program, args, callback=None, timeout_ms=15000, env_extra=None):
    """Roda um comando e chama callback(exit_code, stdout, stderr) ao final.

    Códigos especiais: -1 = interrompido/timeout, -2 = programa não encontrado.
    """
    proc = QProcess()
    if env_extra:
        env = QProcessEnvironment.systemEnvironment()
        for k, v in env_extra.items():
            env.insert(k, v)
        proc.setProcessEnvironment(env)
    timer = QTimer(proc)
    timer.setSingleShot(True)
    state = {"done": False}
    _live_procs.add(proc)

    def finish(code, out, err):
        if state["done"]:
            return
        state["done"] = True
        timer.stop()
        _live_procs.discard(proc)
        proc.deleteLater()
        if callback:
            callback(code, out, err)

    def on_finished(code, status):
        out = bytes(proc.readAllStandardOutput()).decode(errors="replace")
        err = bytes(proc.readAllStandardError()).decode(errors="replace")
        ok = status == QProcess.ExitStatus.NormalExit
        finish(code if ok else -1, out, err if ok else (err or "processo interrompido/timeout"))

    def on_error(error):
        if error == QProcess.ProcessError.FailedToStart:
            finish(-2, "", f"não foi possível iniciar '{program}'")

    proc.finished.connect(on_finished)
    proc.errorOccurred.connect(on_error)
    timer.timeout.connect(proc.kill)
    proc.start(program, list(args))
    timer.start(timeout_ms)
    return proc


def run_sync(program, args):
    """Execução síncrona (só para o encerramento do app)."""
    return QProcess.execute(program, list(args))
