"""Janela principal (layout em cards, tema claro/escuro do sistema) + ícone de bandeja."""
from __future__ import annotations

import sys
import time

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAction, QFontDatabase, QPalette
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QMenu, QPlainTextEdit, QPushButton, QSizePolicy,
                               QSystemTrayIcon, QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from mic_o import __version__
from mic_o.controller import Controller
from mic_o.core.constants import (APP_NAME, MODE_LABEL, MODE_MIC, MODE_OFF, MODE_PLAYBACK,
                                  SOURCE_NAME)
from mic_o.infra.process import run_cmd
from mic_o.ui.consent_dialog import ask_virtual_mic_permission
from mic_o.ui.help_text import HELP_HTML
from mic_o.ui.icons import make_icon
from mic_o.ui.lever import LeverSwitch
from mic_o.ui.theme import ACCENT_MIC, ACCENT_PLAY, build_stylesheet

STATUS = {
    MODE_OFF: ("Desligado", "#8b929c", "Nenhum áudio sendo transmitido."),
    MODE_MIC: ("Microfone ativo", ACCENT_MIC, f"No Discord/apps, escolha a entrada “{SOURCE_NAME}”."),
    MODE_PLAYBACK: ("Saída de áudio ativa", ACCENT_PLAY, "O som do celular toca no fone/caixa do PC."),
}


def make_card(title: str = "") -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(10)
    if title:
        t = QLabel(title.upper())
        t.setObjectName("cardTitle")
        lay.addWidget(t)
    return card, lay


def set_kind(btn: QPushButton, kind: str) -> QPushButton:
    btn.setProperty("kind", kind)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


class MainWindow(QMainWindow):
    def __init__(self, ctl: Controller):
        super().__init__()
        self.ctl = ctl
        self._quitting = False
        self._tray_hint_shown = False
        self._theme_key = None
        self._diag_running = False
        self._consent_dialog_open = False
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(520, 700)
        self.setWindowIcon(make_icon(MODE_MIC))
        self._build_ui()
        self._build_tray()
        self._apply_theme()

        ctl.log.connect(self.append_log)
        ctl.mode_changed.connect(self.on_mode)
        ctl.busy_changed.connect(self.on_busy)
        ctl.devices_changed.connect(self.on_devices)
        ctl.missing_deps.connect(self.on_missing)
        ctl.pair_succeeded.connect(self.on_paired)
        ctl.show_requested.connect(self.show_and_raise)
        ctl.virtual_mic_changed.connect(self.on_virtual_mic)
        ctl.consent_needed.connect(self.on_consent_needed)
        ctl.receiver_changed.connect(self.on_receiver)
        self.on_mode(MODE_OFF)
        self.on_virtual_mic(False)
        self.on_receiver(ctl.rx_state, ctl.rx_detail)

    # ---------------------------------------------------------------- tema
    def _apply_theme(self):
        pal = QApplication.palette()
        key = pal.color(QPalette.ColorRole.Window).rgb()
        if key == self._theme_key:
            return
        self._theme_key = key
        self.setStyleSheet(build_stylesheet(pal))

    def changeEvent(self, event):
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self._apply_theme()
        super().changeEvent(event)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        central = QWidget()
        central.setObjectName("root")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 18, 20, 14)
        root.setSpacing(12)

        # cabeçalho
        head = QHBoxLayout()
        head.setSpacing(12)
        self.head_icon = QLabel()
        self.head_icon.setFixedSize(46, 46)
        head.addWidget(self.head_icon)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel(APP_NAME)
        title.setObjectName("appTitle")
        sub = QLabel(f"Celular Android como microfone virtual  ·  v{__version__}")
        sub.setObjectName("muted")
        titles.addWidget(title)
        titles.addWidget(sub)
        head.addLayout(titles, 1)
        root.addLayout(head)

        self.warn = QLabel()
        self.warn.setObjectName("banner")
        self.warn.setWordWrap(True)
        self.warn.setTextFormat(Qt.TextFormat.RichText)
        self.warn.hide()
        root.addWidget(self.warn)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._tab_control(), "Controle")
        self.tabs.addTab(self._tab_wifi(), "Wi-Fi")
        self.tabs.addTab(self._tab_app(), "App")
        self.tabs.addTab(self._tab_diag(), "Diagnóstico")
        self.tabs.addTab(self._tab_help(), "Ajuda")
        root.addWidget(self.tabs, 1)

        # log recolhível
        self.log_toggle = set_kind(QPushButton("Mostrar log ▾"), "flat")
        self.log_toggle.clicked.connect(self._toggle_log)
        root.addWidget(self.log_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(500)
        self.log_view.setFixedHeight(120)
        self.log_view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.log_view.hide()
        root.addWidget(self.log_view)

    def _toggle_log(self):
        show = not self.log_view.isVisible()
        self.log_view.setVisible(show)
        self.log_toggle.setText("Ocultar log ▴" if show else "Mostrar log ▾")

    def _tab_control(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        # --- celular
        card, cl = make_card("Celular")
        row = QHBoxLayout()
        self.combo = QComboBox()
        self.combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.combo.currentIndexChanged.connect(self.on_combo)
        row.addWidget(self.combo, 1)
        btn = set_kind(QPushButton("↻"), "flat")
        btn.setFixedWidth(42)
        btn.setToolTip("Atualizar lista de celulares")
        btn.clicked.connect(self.ctl.refresh_devices)
        row.addWidget(btn)
        cl.addLayout(row)
        lay.addWidget(card)

        # --- estado + alavanca + botões
        card, cl = make_card("Estado")
        self.status_lbl = QLabel()
        self.status_lbl.setObjectName("status")
        self.status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_sub = QLabel()
        self.status_sub.setObjectName("muted")
        self.status_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_sub.setWordWrap(True)
        cl.addWidget(self.status_lbl)
        cl.addWidget(self.status_sub)
        self.lever = LeverSwitch()
        self.lever.clicked.connect(self.ctl.toggle)
        cl.addWidget(self.lever)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_mic = set_kind(QPushButton("Microfone"), "mic")
        self.btn_play = set_kind(QPushButton("Saída de áudio"), "play")
        self.btn_stop = set_kind(QPushButton("Parar"), "danger")
        for b in (self.btn_mic, self.btn_play, self.btn_stop):
            b.setMinimumHeight(42)
            row.addWidget(b, 1)
        self.btn_mic.clicked.connect(lambda: self.ctl.request_mode(MODE_MIC))
        self.btn_play.clicked.connect(lambda: self.ctl.request_mode(MODE_PLAYBACK))
        self.btn_stop.clicked.connect(self.ctl.stop)
        cl.addLayout(row)
        lay.addWidget(card)

        # --- microfone virtual
        card, cl = make_card("Microfone virtual")
        row = QHBoxLayout()
        self.vmic_lbl = QLabel()
        self.vmic_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.vmic_lbl.setWordWrap(True)
        row.addWidget(self.vmic_lbl, 1)
        self.btn_copy = QPushButton("Copiar nome")
        self.btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(SOURCE_NAME))
        self.btn_create = set_kind(QPushButton("Criar microfone virtual"), "mic")
        self.btn_create.clicked.connect(self.ctl.request_virtual_mic)
        row.addWidget(self.btn_copy)
        row.addWidget(self.btn_create)
        cl.addLayout(row)
        lay.addWidget(card)

        lay.addStretch(1)
        return w

    def _tab_wifi(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        cfg = self.ctl.cfg

        card, cl = make_card("1 · Parear (só na primeira vez)")
        self.pair_addr = QLineEdit()
        self.pair_addr.setPlaceholderText("IP:PORTA do pareamento (ex.: 192.168.0.15:37123)")
        self.pair_code = QLineEdit()
        self.pair_code.setMaxLength(6)
        self.pair_code.setPlaceholderText("Código de 6 dígitos")
        b_pair = set_kind(QPushButton("Parear"), "mic")
        b_pair.clicked.connect(lambda: self.ctl.pair(self.pair_addr.text(), self.pair_code.text()))
        for x in (self.pair_addr, self.pair_code, b_pair):
            cl.addWidget(x)
        lay.addWidget(card)

        card, cl = make_card("2 · Conectar")
        self.conn_addr = QLineEdit(cfg.get("last_connect") or (cfg.get("last_ip", "") + ":" if cfg.get("last_ip") else ""))
        self.conn_addr.setPlaceholderText("IP:PORTA principal (ex.: 192.168.0.15:41235)")
        cl.addWidget(self.conn_addr)
        row = QHBoxLayout()
        b_conn = set_kind(QPushButton("Conectar"), "mic")
        b_disc = QPushButton("Desconectar")
        b_conn.clicked.connect(lambda: self.ctl.connect_wifi(self.conn_addr.text()))
        b_disc.clicked.connect(lambda: self.ctl.disconnect_wifi(self.conn_addr.text()))
        row.addWidget(b_conn, 1)
        row.addWidget(b_disc, 1)
        cl.addLayout(row)
        lay.addWidget(card)

        note = QLabel("A <b>porta principal</b> (tela de Depuração sem fio) é diferente da porta de "
                      "pareamento e <b>costuma mudar</b> quando você desliga e liga a depuração Wi-Fi.")
        note.setObjectName("muted")
        note.setTextFormat(Qt.TextFormat.RichText)
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return w

    def _tab_app(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        card, cl = make_card("App do celular (sem depuração USB/Wi-Fi)")
        info = QLabel("Instale o app <b>mic.o</b> no celular, digite o endereço e o PIN abaixo e toque em "
                      "<b>Conectar</b>. O áudio chega no microfone virtual "
                      f"<b>{SOURCE_NAME}</b>. Celular e PC na <b>mesma rede Wi-Fi</b>.")
        info.setObjectName("muted")
        info.setWordWrap(True)
        info.setTextFormat(Qt.TextFormat.RichText)
        cl.addWidget(info)
        self.rx_status = QLabel()
        self.rx_status.setObjectName("status")
        self.rx_status.setTextFormat(Qt.TextFormat.RichText)
        cl.addWidget(self.rx_status)
        self.btn_rx = set_kind(QPushButton("Ativar receptor"), "mic")
        self.btn_rx.setMinimumHeight(42)
        self.btn_rx.clicked.connect(self._toggle_receiver)
        cl.addWidget(self.btn_rx)
        lay.addWidget(card)

        card, cl = make_card("Digite isto no app")
        self.rx_addr = QLabel()
        self.rx_addr.setObjectName("big")
        self.rx_addr.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.rx_pin = QLabel()
        self.rx_pin.setObjectName("big")
        self.rx_pin.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row = QHBoxLayout()
        a = QVBoxLayout()
        a.addWidget(QLabel("Endereço"))
        a.addWidget(self.rx_addr)
        p = QVBoxLayout()
        p.addWidget(QLabel("PIN"))
        p.addWidget(self.rx_pin)
        row.addLayout(a, 3)
        row.addLayout(p, 2)
        cl.addLayout(row)
        row = QHBoxLayout()
        b1 = QPushButton("Copiar endereço")
        b2 = QPushButton("Copiar PIN")
        b3 = set_kind(QPushButton("Novo PIN"), "flat")
        b1.clicked.connect(lambda: QApplication.clipboard().setText(self._addr_text()))
        b2.clicked.connect(lambda: QApplication.clipboard().setText(self.ctl.app_pin))
        b3.clicked.connect(self.ctl.regenerate_pin)
        for b in (b1, b2, b3):
            row.addWidget(b)
        cl.addLayout(row)
        lay.addWidget(card)

        note = QLabel("Teste rápido: no navegador do celular abra <b>http://ENDEREÇO</b>; deve aparecer "
                      "“mic.o: receptor ativo”. Se não abrir, libere a porta no firewall: "
                      "<code>sudo ufw allow 8765/tcp</code> (ufw) ou "
                      "<code>sudo firewall-cmd --add-port=8765/tcp</code> (firewalld).")
        note.setObjectName("muted")
        note.setTextFormat(Qt.TextFormat.RichText)
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return w

    def _addr_text(self) -> str:
        info = self.ctl.app_info()
        return f"{info['ip']}:{info['port']}"

    def _toggle_receiver(self):
        if self.ctl.receiver is None:
            self.ctl.start_receiver()
        else:
            self.ctl.stop_receiver()

    def on_receiver(self, state: str, detail: str):
        text, color = {
            "off": ("Receptor desligado", "#8b929c"),
            "waiting": ("Aguardando o celular…", ACCENT_PLAY),
            "connected": (f"Conectado: {detail}", ACCENT_MIC),
            "error": (f"Erro: {detail}", "#ef4444"),
        }.get(state, (state, "#8b929c"))
        self.rx_status.setText(f'<span style="color:{color}">●</span>&nbsp; {text}')
        on = state in ("waiting", "connected")
        self.btn_rx.setText("Desativar receptor" if on else "Ativar receptor")
        set_kind(self.btn_rx, "danger" if on else "mic")
        self.btn_rx.style().unpolish(self.btn_rx)
        self.btn_rx.style().polish(self.btn_rx)
        info = self.ctl.app_info()
        self.rx_addr.setText(f"{info['ip']}:{info['port']}")
        self.rx_pin.setText(info["pin"])

    def _tab_diag(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        card, cl = make_card("Diagnóstico")
        info = QLabel("Confere programas, servidor de áudio, cria/reaproveita o microfone virtual e "
                      "<b>toca um tom para verificar se o áudio chega até ele</b>. "
                      "Se um celular estiver conectado, também checa a versão do Android.")
        info.setObjectName("muted")
        info.setWordWrap(True)
        info.setTextFormat(Qt.TextFormat.RichText)
        cl.addWidget(info)
        self.btn_diag = set_kind(QPushButton("Executar diagnóstico"), "mic")
        self.btn_diag.clicked.connect(self.run_diagnostic)
        cl.addWidget(self.btn_diag)
        lay.addWidget(card)
        self.diag_out = QPlainTextEdit()
        self.diag_out.setReadOnly(True)
        self.diag_out.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.diag_out.setPlaceholderText("O resultado aparece aqui…")
        lay.addWidget(self.diag_out, 1)
        return w

    def _tab_help(self) -> QWidget:
        tb = QTextBrowser()
        tb.setOpenExternalLinks(True)
        tb.setHtml(HELP_HTML)
        return tb

    # --------------------------------------------------------- diagnóstico
    def run_diagnostic(self):
        if self._diag_running:
            return
        self._diag_running = True
        self.btn_diag.setEnabled(False)
        self.btn_diag.setText("Executando…")
        self.diag_out.setPlainText("Executando testes (leva alguns segundos)…")

        def done(code, out, err):
            self._diag_running = False
            self.btn_diag.setEnabled(True)
            self.btn_diag.setText("Executar diagnóstico")
            self.diag_out.setPlainText((out + ("\n" + err if err.strip() else "")).strip() or f"código {code}")
            self.ctl.refresh_devices()

        run_cmd(sys.executable, ["-m", "mic_o", "--selftest"], done, 90000, {"PYTHONUNBUFFERED": "1"})

    # ----------------------------------------------------------- permissão
    def on_consent_needed(self):
        if self._consent_dialog_open:
            return
        self._consent_dialog_open = True
        try:
            self.show_and_raise()                 # garante que o usuário veja o pedido (mesmo com --minimized)
            self.ctl.set_consent(ask_virtual_mic_permission(self))
        finally:
            self._consent_dialog_open = False

    # -------------------------------------------------------------- bandeja
    def _build_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(make_icon(MODE_OFF), self)
        menu = QMenu()
        self.tray_status = QAction("Desligado")
        self.tray_status.setEnabled(False)
        menu.addAction(self.tray_status)
        menu.addSeparator()
        for text, slot in (("Alternar Microfone ⇄ Saída", self.ctl.toggle),
                           ("Ativar Microfone", lambda: self.ctl.request_mode(MODE_MIC)),
                           ("Ativar Saída de Áudio", lambda: self.ctl.request_mode(MODE_PLAYBACK)),
                           ("Desligar / Parar", self.ctl.stop)):
            act = QAction(text, menu)
            act.triggered.connect(slot)
            menu.addAction(act)
        menu.addSeparator()
        a_show = QAction("Abrir janela", menu)
        a_show.triggered.connect(self.show_and_raise)
        menu.addAction(a_show)
        a_quit = QAction("Sair", menu)
        a_quit.triggered.connect(self.quit_app)
        menu.addAction(a_quit)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible():
                self.hide()
            else:
                self.show_and_raise()
        elif reason == QSystemTrayIcon.ActivationReason.MiddleClick:
            self.ctl.toggle()

    def show_and_raise(self):
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def quit_app(self):
        self._quitting = True
        QApplication.quit()

    def closeEvent(self, event):
        if self.tray is not None and not self._quitting:
            event.ignore()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self.tray.showMessage(APP_NAME, "Continuo rodando na bandeja. Use “Sair” no menu para fechar.",
                                      QSystemTrayIcon.MessageIcon.Information, 3000)
        else:
            self._quitting = True
            event.accept()
            QApplication.quit()

    # ------------------------------------------------------------- slots
    def append_log(self, msg: str):
        self.log_view.appendPlainText(f"[{time.strftime('%H:%M:%S')}] {msg}")

    def on_combo(self, idx: int):
        self.ctl.select_serial(self.combo.itemData(idx) or "")

    def on_devices(self, devs: list, selected: str):
        self.combo.blockSignals(True)
        self.combo.clear()
        if not devs:
            self.combo.addItem("Nenhum celular — use USB ou a aba Wi-Fi", "")
        for d in devs:
            self.combo.addItem(d.label, d.serial)
        i = self.combo.findData(selected)
        if i >= 0:
            self.combo.setCurrentIndex(i)
        self.combo.blockSignals(False)

    def on_missing(self, missing: list):
        if not missing:
            self.warn.hide()
            return
        self.warn.setText("<b>Programas ausentes:</b> " + ", ".join(missing) +
                          ".<br>Veja a aba <b>Ajuda → Instalar as dependências</b> "
                          "(Arch/CachyOS, Ubuntu/Debian, Fedora).")
        self.warn.show()

    def on_paired(self, ip: str):
        if not self.conn_addr.text().strip():
            self.conn_addr.setText(ip + ":")
        self.pair_code.clear()

    def on_virtual_mic(self, ready: bool):
        if ready:
            self.vmic_lbl.setText(f'<span style="color:{ACCENT_MIC}">●</span>&nbsp; Pronto: '
                                  f'<b>{SOURCE_NAME}</b>')
        elif self.ctl.consent is False:
            self.vmic_lbl.setText('<span style="color:#ef4444">●</span>&nbsp; Desativado — você '
                                  'recusou a criação')
        else:
            self.vmic_lbl.setText('<span style="color:#8b929c">●</span>&nbsp; Ainda não criado')
        self.btn_copy.setVisible(ready)
        self.btn_create.setVisible(not ready)

    def on_busy(self, busy: bool):
        self.lever.set_busy(busy)
        self.btn_mic.setEnabled(not busy)
        self.btn_play.setEnabled(not busy)
        self.btn_stop.setEnabled(busy or self.ctl.mode != MODE_OFF)

    def on_mode(self, mode: str):
        title, color, sub = STATUS[mode]
        self.status_lbl.setText(f'<span style="color:{color}">●</span>&nbsp; {title}')
        self.status_sub.setText(sub)
        self.lever.set_mode(mode)
        self.btn_stop.setEnabled(self.ctl.busy or mode != MODE_OFF)
        icon = make_icon(mode)
        self.setWindowIcon(icon)
        self.head_icon.setPixmap(icon.pixmap(46, 46))
        if self.tray is not None:
            self.tray.setIcon(icon)
            self.tray.setToolTip(f"{APP_NAME}: {MODE_LABEL[mode]}")
            self.tray_status.setText(f"Estado: {MODE_LABEL[mode]}")
