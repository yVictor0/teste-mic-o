from mic_o.core.parsers import parse_adb_devices, parse_pactl_short, parse_sink_inputs
from mic_o.services.scrcpy import build_args, parse_version, source_for_mode

ADB = """List of devices attached
R58M123ABC             device usb:1-2 product:a52 model:SM_A525M device:a52q transport_id:3
192.168.0.15:41235     unauthorized transport_id:4
"""


def test_adb_devices():
    devs = parse_adb_devices(ADB)
    assert [d.serial for d in devs] == ["R58M123ABC", "192.168.0.15:41235"]
    assert devs[0].model == "SM A525M" and devs[0].state == "device"
    assert devs[1].state == "unauthorized" and "aceite o pop-up" in devs[1].label


def test_pactl_short():
    text = "0\talsa_output.pci\tPipeWire\ts32le 2ch 48000Hz\tRUNNING\n1\tAndroidMic_Sink\tx\ty\tIDLE\n"
    assert [n for _, n in parse_pactl_short(text)] == ["alsa_output.pci", "AndroidMic_Sink"]


def test_sink_inputs():
    text = ('Sink Input #42\n\tProperties:\n\t\tapplication.name = "scrcpy"\n'
            '\t\tapplication.process.id = "1234"\n\t\tapplication.process.binary = "scrcpy"\n'
            'Sink Input #43\n\tProperties:\n\t\tapplication.name = "Firefox"\n')
    a, b = parse_sink_inputs(text)
    assert (a.id, a.pid, a.name) == (42, 1234, "scrcpy")
    assert (b.id, b.pid) == (43, None)


def test_scrcpy_args():
    assert source_for_mode("mic") == "mic" and source_for_mode("playback") == "playback"
    assert build_args("abc", "mic", True) == ["-s", "abc", "--no-video", "--no-window",
                                               "--no-control", "--audio-source=mic"]
    assert "--no-window" not in build_args("abc", "mic", False)
    assert parse_version("scrcpy 3.1 <https://github.com/Genymobile/scrcpy>") == (3, 1)
