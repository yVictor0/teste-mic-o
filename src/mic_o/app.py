"""Ponto de entrada: argumentos de linha de comando, instância única e inicialização da GUI."""
from __future__ import annotations

import argparse
import signal
import sys

from mic_o import __version__
from mic_o.core.constants import APP_ID, APP_NAME


def _parse(argv):
    parser = argparse.ArgumentParser(prog="mic-o", description=f"{APP_NAME} — celular Android como microfone virtual")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--toggle", action="store_true", help="alterna Microfone ⇄ Saída de Áudio")
    group.add_argument("--mic", action="store_true", help="ativa o modo Microfone")
    group.add_argument("--playback", action="store_true", help="ativa o modo Saída de Áudio")
    group.add_argument("--stop", action="store_true", help="desliga o scrcpy")
    group.add_argument("--selftest", action="store_true",
                       help="roda o diagnóstico completo (cria o mic virtual de teste, toca um tom e confere) e sai")
    group.add_argument("--install-desktop", action="store_true",
                       help="cria o atalho no menu de aplicativos (com ícone) e sai")
    group.add_argument("--uninstall-desktop", action="store_true",
                       help="remove o atalho e os ícones do menu de aplicativos e sai")
    parser.add_argument("--minimized", action="store_true", help="inicia direto na bandeja")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    return parser.parse_known_args(argv)


def main(argv=None) -> int:
    args, qt_args = _parse(sys.argv[1:] if argv is None else argv)

    # Tarefas que não precisam de Qt
    if args.selftest:
        from mic_o.services.diagnostics import run_selftest
        return run_selftest()
    if args.install_desktop or args.uninstall_desktop:
        from mic_o.infra import desktop
        if args.install_desktop:
            files = desktop.install_desktop_entry()
            print(f"Atalho instalado ({len(files)} arquivos). Procure por '{APP_NAME}' no menu de aplicativos.")
        else:
            files = desktop.uninstall_desktop_entry()
            print(f"Removidos {len(files)} arquivos.")
        return 0

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from mic_o.controller import Controller
    from mic_o.core.config import ConfigStore
    from mic_o.infra.ipc import CommandServer, send_to_running
    from mic_o.ui.main_window import MainWindow

    cmd = next((c for c in ("toggle", "mic", "playback", "stop") if getattr(args, c)), None)

    app = QApplication([sys.argv[0]] + qt_args)
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName(APP_ID)          # casa a janela com mic-o.desktop (ícone no dock/painel)
    app.setQuitOnLastWindowClosed(False)

    # Já existe uma instância? Repassa o comando e sai.
    if send_to_running(cmd or ("ping" if args.minimized else "show")):
        return 0
    if cmd == "stop":                       # sem GUI: encerra o scrcpy registrado, se houver
        print("scrcpy encerrado." if ConfigStore().kill_from_state_file() else "Nada para desligar.")
        return 0

    ctl = Controller()
    server = CommandServer()
    if not server.listen():
        print("Aviso: não foi possível abrir o socket de comandos.", file=sys.stderr)
    server.command.connect(ctl.handle_command)

    win = MainWindow(ctl)
    app.aboutToQuit.connect(ctl.shutdown)
    if not (args.minimized and win.tray is not None):
        win.show()
    if cmd:
        ctl.handle_command(cmd)             # executado após a 1ª varredura de dispositivos
    QTimer.singleShot(0, ctl.startup)

    # Ctrl+C no terminal
    signal.signal(signal.SIGINT, lambda *_: win.quit_app())
    keepalive = QTimer()
    keepalive.start(500)
    keepalive.timeout.connect(lambda: None)

    return app.exec()
