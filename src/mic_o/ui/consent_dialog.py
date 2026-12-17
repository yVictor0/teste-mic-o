"""Diálogo que pede permissão para criar o microfone virtual."""
from __future__ import annotations

from PySide6.QtWidgets import QMessageBox, QWidget

from mic_o.core.constants import APP_NAME, MODE_MIC, SINK_NAME, SOURCE_NAME
from mic_o.ui.icons import make_icon

TITLE = "Criar microfone virtual?"
TEXT = (f"Para usar o celular como microfone, o {APP_NAME} precisa criar um "
        f"microfone virtual no seu sistema de áudio.")
DETAILS = (
    "O que será criado (via pactl):\n"
    f"  • {SINK_NAME} — saída virtual que recebe o áudio do celular\n"
    f"  • {SOURCE_NAME} — a entrada que você escolhe no Discord, OBS, Zoom…\n\n"
    "Seus dispositivos de áudio reais não são alterados. Os dispositivos virtuais "
    f"duram só enquanto o {APP_NAME} estiver aberto e são removidos ao sair.\n\n"
    "Você pode mudar de ideia depois pelo botão “Criar microfone virtual”."
)


def ask_virtual_mic_permission(parent: QWidget | None = None) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle(TITLE)
    box.setIconPixmap(make_icon(MODE_MIC).pixmap(64, 64))
    box.setText(f"<b>{TITLE}</b><br><br>{TEXT}")
    box.setInformativeText(DETAILS)
    allow = box.addButton("Permitir e criar", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Agora não", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(allow)
    box.exec()
    return box.clickedButton() is allow
