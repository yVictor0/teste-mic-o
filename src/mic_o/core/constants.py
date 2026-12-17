"""Constantes compartilhadas por todas as camadas."""
from __future__ import annotations

import re

APP_ID = "mic-o"
APP_NAME = "mic.o"
LEGACY_APP_ID = "android-audio-bridge"   # nome antigo (só usado para migrar a config)

# Dispositivos virtuais de áudio
SINK_NAME = "AndroidMic_Sink"            # sink virtual: recebe o áudio do celular no modo mic
SOURCE_NAME = "Microfone_Celular"        # microfone virtual que os apps (Discord, OBS…) enxergam

# Modos de operação
MODE_OFF, MODE_MIC, MODE_PLAYBACK = "off", "mic", "playback"
MODE_LABEL = {MODE_OFF: "Desligado", MODE_MIC: "Microfone", MODE_PLAYBACK: "Saída de Áudio"}

CONSENT_KEY = "virtual_mic_consent"      # None = nunca perguntou | True = permitiu | False = recusou

RECEIVER_KEY = "receiver_enabled"         # receptor do app ligado?
APP_PORT_DEFAULT = 8765

REQUIRED_TOOLS = ("adb", "scrcpy", "pactl")
VALID_COMMANDS = {"toggle", "mic", "playback", "stop", "show", "ping"}

ADDR_RE = re.compile(r"^[A-Za-z0-9.\-]+:\d{1,5}$")
CODE_RE = re.compile(r"^\d{6}$")
AUDIO_FAIL_RE = re.compile(
    r"(audio.*(not supported|unsupported|disabled|failed|cannot|could not)"
    r"|(not supported|unsupported).*audio|(unknown|invalid) audio source)", re.I)

STATE_HINT = {
    "unauthorized": "não autorizado — aceite o pop-up no celular",
    "offline": "offline",
    "authorizing": "autorizando…",
    "no permissions": "sem permissão (regras udev)",
}
