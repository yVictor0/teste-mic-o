"""Controller + receptor do app (com receptor e áudio falsos)."""
import pytest

import mic_o.controller as controller_mod
from mic_o.controller import Controller
from mic_o.core.config import ConfigStore
from mic_o.core.constants import CONSENT_KEY, RECEIVER_KEY


class FakeAudio:
    def __init__(self, exists=False):
        self.exists = exists
        self.ensure_calls = 0
        self.owned_modules = []

    def probe_virtual_mic(self, cb):
        cb(self.exists)

    def unload_owned(self, runner):
        pass

    def ensure_virtual_mic(self, cb):
        self.ensure_calls += 1
        created = not self.exists
        self.exists = True
        cb(True, created)


class FakeReceiver:
    instances = []
    fail_start = False

    def __init__(self, pin, port, on_event=None, **kw):
        self.pin, self.port, self.on_event = pin, port, on_event
        self.started = self.stopped = False
        FakeReceiver.instances.append(self)

    def start(self):
        if FakeReceiver.fail_start:
            raise OSError("Address already in use")
        self.started = True
        return self.port

    def stop(self):
        self.stopped = True


@pytest.fixture
def make(tmp_path, monkeypatch):
    FakeReceiver.instances, FakeReceiver.fail_start = [], False
    monkeypatch.setattr(controller_mod, "PhoneReceiver", FakeReceiver)

    def _make(cfg=None, mic_exists=False):
        store = ConfigStore(tmp_path / "cfg")
        if cfg:
            store.save(cfg)
        ctl = Controller(store)
        ctl.audio = FakeAudio(mic_exists)
        ctl.states, ctl.asked = [], []
        ctl.receiver_changed.connect(lambda s, d: ctl.states.append((s, d)))
        ctl.consent_needed.connect(lambda: ctl.asked.append(1))
        return ctl
    return _make


def test_start_with_mic_ready_opens_receiver_and_waits(make, tmp_path):
    ctl = make({CONSENT_KEY: True})
    ctl.virtual_mic_ready = True
    ctl.start_receiver()
    rx = FakeReceiver.instances[0]
    assert rx.started and rx.port == 8765 and len(rx.pin) == 6
    assert ctl.states[-1] == ("waiting", "")
    assert ConfigStore(tmp_path / "cfg").load()[RECEIVER_KEY] is True


def test_start_without_permission_asks_first_and_does_not_open(make):
    ctl = make()
    ctl.start_receiver()
    assert ctl.asked == [1] and FakeReceiver.instances == []


def test_start_then_accept_creates_mic_and_opens_receiver(make):
    ctl = make()
    ctl.start_receiver()
    ctl.set_consent(True)
    assert ctl.audio.ensure_calls == 1
    assert FakeReceiver.instances[0].started and ctl.states[-1] == ("waiting", "")


def test_start_then_decline_leaves_receiver_off(make):
    ctl = make()
    ctl.start_receiver()
    ctl.set_consent(False)
    assert FakeReceiver.instances == [] and ctl.states[-1] == ("off", "")


def test_autostart_when_enabled_and_mic_exists(make):
    ctl = make({RECEIVER_KEY: True}, mic_exists=True)
    ctl._on_probe(True)
    assert FakeReceiver.instances and FakeReceiver.instances[0].started


def test_not_started_on_launch_when_disabled(make):
    ctl = make({CONSENT_KEY: True}, mic_exists=True)
    ctl._on_probe(True)
    assert FakeReceiver.instances == []


def test_events_drive_states(make):
    ctl = make({CONSENT_KEY: True})
    ctl.virtual_mic_ready = True
    ctl.start_receiver()
    rx = FakeReceiver.instances[0]
    rx.on_event("connected", "Pixel 7")
    assert ctl.states[-1] == ("connected", "Pixel 7")
    rx.on_event("disconnected", "")
    assert ctl.states[-1] == ("waiting", "")


def test_port_in_use_reports_error(make):
    ctl = make({CONSENT_KEY: True})
    ctl.virtual_mic_ready = True
    FakeReceiver.fail_start = True
    ctl.start_receiver()
    assert ctl.states[-1][0] == "error" and ctl.receiver is None


def test_stop_receiver_persists_and_stops(make, tmp_path):
    ctl = make({CONSENT_KEY: True})
    ctl.virtual_mic_ready = True
    ctl.start_receiver()
    ctl.stop_receiver()
    assert FakeReceiver.instances[0].stopped and ctl.receiver is None
    assert ctl.states[-1] == ("off", "")
    assert ConfigStore(tmp_path / "cfg").load()[RECEIVER_KEY] is False


def test_pin_is_stable_and_regenerates_live(make):
    ctl = make({CONSENT_KEY: True})
    pin = ctl.app_pin
    assert ctl.app_pin == pin and len(pin) == 6
    ctl.virtual_mic_ready = True
    ctl.start_receiver()
    ctl.regenerate_pin()
    assert ctl.app_pin != pin and FakeReceiver.instances[0].pin == ctl.app_pin


def test_app_info_has_ip_port_pin(make):
    ctl = make()
    info = ctl.app_info()
    assert info["port"] == 8765 and len(info["pin"]) == 6 and info["ip"].count(".") == 3


def test_shutdown_stops_receiver(make):
    ctl = make({CONSENT_KEY: True})
    ctl.virtual_mic_ready = True
    ctl.start_receiver()
    ctl.shutdown()
    assert FakeReceiver.instances[0].stopped
