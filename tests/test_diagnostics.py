import array
import math
import wave

from mic_o.core.constants import SINK_NAME, SOURCE_NAME
from mic_o.services import diagnostics as d


class FakeSystem:
    """Simula pactl/adb/scrcpy de forma síncrona."""

    def __init__(self, scrcpy="scrcpy 3.1 <https://github.com/Genymobile/scrcpy>", audio_up=True,
                 android="14", devices=True, sinks=(), sources=()):
        self.scrcpy, self.audio_up, self.android, self.devices = scrcpy, audio_up, android, devices
        self.sinks, self.sources = list(sinks), list(sources)
        self.unloaded, self.next_id = [], 200

    def __call__(self, program, args, timeout_s=10, env=None):
        args = list(args)
        if program == "scrcpy":
            return (0, self.scrcpy, "") if args == ["--version"] else (0, "--audio-source=...\n--no-window", "")
        if program == "pactl":
            if not self.audio_up:
                return 1, "", "Connection refused"
            if args == ["info"]:
                return 0, "Server Name: PulseAudio (on PipeWire 1.2.7)\n", ""
            if args[:3] == ["list", "short", "sinks"]:
                return 0, "".join(f"{i}\t{n}\tx\n" for i, n in enumerate(self.sinks)), ""
            if args[:3] == ["list", "short", "sources"]:
                return 0, "".join(f"{i}\t{n}\tx\n" for i, n in enumerate(self.sources)), ""
            if args[0] == "load-module":
                (self.sinks if args[1] == "module-null-sink" else self.sources).append(
                    SINK_NAME if args[1] == "module-null-sink" else SOURCE_NAME)
                self.next_id += 1
                return 0, f"{self.next_id}\n", ""
            if args[0] == "unload-module":
                self.unloaded.append(args[1])
                return 0, "", ""
        if program == "adb":
            if args[:2] == ["devices", "-l"]:
                out = "List of devices attached\n"
                if self.devices:
                    out += "R58M device usb:1-2 product:a52 model:SM_A525M device:a52q transport_id:3\n"
                return 0, out, ""
            if "getprop" in args:
                return 0, self.android + "\n", ""
        return 1, "", "unexpected"


ALL = {"adb", "scrcpy", "pactl", "paplay", "parecord", "pacat"}


def make(system, have=ALL, loopback=lambda s, m: (True, "sinal recebido (RMS 11000)"),
         app_loopback=lambda s, m: (True, "sinal recebido (RMS 9000)")):
    return d.Diagnostics(run=system, which=lambda t: f"/usr/bin/{t}" if t in have else None,
                         loopback=loopback, app_loopback=app_loopback)


def status(checks, fragment):
    return next(c.status for c in checks if fragment in c.name)


def test_everything_ok_creates_tests_and_cleans_up():
    sysm = FakeSystem()
    diag = make(sysm)
    checks = diag.run_all()
    assert not diag.failed
    assert all(c.status in (d.OK,) for c in checks), [(c.name, c.status) for c in checks if c.status != d.OK]
    assert status(checks, "Criar/reaproveitar") == d.OK
    assert any("criado agora" in c.detail for c in checks)
    assert len(sysm.unloaded) == 2                      # removeu o que o teste criou
    assert "tudo funcionando" in d.format_report(checks)


def test_does_not_remove_a_mic_that_already_existed():
    sysm = FakeSystem(sinks=[SINK_NAME], sources=[SOURCE_NAME])
    diag = make(sysm)
    diag.run_all()
    assert sysm.unloaded == []
    assert any("já existia" in c.detail for c in diag.checks)


def test_missing_tool_fails():
    diag = make(FakeSystem(), have=ALL - {"scrcpy"})
    diag.run_all()
    assert diag.failed and status(diag.checks, "'scrcpy'") == d.FAIL


def test_old_scrcpy_fails():
    diag = make(FakeSystem(scrcpy="scrcpy 1.25"))
    diag.run_all()
    assert status(diag.checks, "Versão do scrcpy") == d.FAIL


def test_audio_server_down_skips_virtual_mic():
    diag = make(FakeSystem(audio_up=False))
    diag.run_all()
    assert status(diag.checks, "Servidor de áudio") == d.FAIL
    assert not any("Criar/reaproveitar" in c.name for c in diag.checks)


def test_silent_loopback_fails():
    diag = make(FakeSystem(), loopback=lambda s, m: (False, "silêncio (RMS 0)"))
    diag.run_all()
    assert status(diag.checks, "Áudio flui") == d.FAIL and diag.failed


def test_loopback_receives_the_virtual_device_names():
    seen = []
    diag = make(FakeSystem(), loopback=lambda s, m: seen.append((s, m)) or (True, "ok"))
    diag.run_all()
    assert seen == [(SINK_NAME, SOURCE_NAME)]


def test_no_paplay_skips_loopback_with_warning():
    diag = make(FakeSystem(), have=ALL - {"paplay"})
    diag.run_all()
    assert status(diag.checks, "Áudio flui") == d.SKIP
    assert status(diag.checks, "'paplay'") == d.WARN and not diag.failed


def test_no_phone_is_only_a_warning():
    diag = make(FakeSystem(devices=False))
    diag.run_all()
    assert status(diag.checks, "Celulares") == d.WARN and not diag.failed


def test_android_versions():
    for ver, expected, text in (("10", d.FAIL, "11+"), ("12", d.OK, "output"), ("14", d.OK, "suportados")):
        diag = make(FakeSystem(android=ver))
        diag.run_all()
        c = next(c for c in diag.checks if c.name.startswith("Android"))
        assert c.status == expected and text in c.detail


def test_rms_of_tone_and_silence(tmp_path):
    tone = tmp_path / "t.wav"
    d._make_tone(str(tone), seconds=0.5)
    rms = d.rms_of_wav_bytes(tone.read_bytes())
    assert abs(rms - 0.5 * 32767 / math.sqrt(2)) < 300

    sil = tmp_path / "s.wav"
    with wave.open(str(sil), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(array.array("h", [0] * 4800).tobytes())
    assert d.rms_of_wav_bytes(sil.read_bytes()) == 0.0
    assert d.rms_of_wav_bytes(b"") == 0.0


def test_rms_tolerates_truncated_header():
    pcm = array.array("h", [1000, -1000] * 100).tobytes()
    data = b"RIFF\xff\xff\xff\xffWAVEfmt " + b"\x00" * 20 + b"data\xff\xff\xff\xff" + pcm
    assert abs(d.rms_of_wav_bytes(data) - 1000) < 1


def test_app_path_checked_and_failure_reported():
    seen = []
    diag = make(FakeSystem(), app_loopback=lambda s, m: seen.append((s, m)) or (False, "silêncio (RMS 3)"))
    diag.run_all()
    assert seen == [(SINK_NAME, SOURCE_NAME)]
    assert status(diag.checks, "Caminho do app") == d.FAIL and diag.failed


def test_app_path_ok_and_skipped_without_pacat():
    diag = make(FakeSystem())
    diag.run_all()
    assert status(diag.checks, "Caminho do app") == d.OK
    diag = make(FakeSystem(), have=ALL - {"pacat"})
    diag.run_all()
    assert status(diag.checks, "Caminho do app") == d.SKIP and not diag.failed
