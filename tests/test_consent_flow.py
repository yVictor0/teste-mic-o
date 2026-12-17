"""Fluxo de permissão do microfone virtual no Controller (com áudio falso)."""
import pytest

from mic_o.controller import Controller
from mic_o.core.config import ConfigStore
from mic_o.core.constants import CONSENT_KEY, MODE_MIC, SINK_NAME


class FakeAudio:
    def __init__(self, exists=False):
        self.exists = exists
        self.ensure_calls = 0
        self.owned_modules = []

    def probe_virtual_mic(self, cb):
        cb(self.exists)

    def ensure_virtual_mic(self, cb):
        self.ensure_calls += 1
        created = not self.exists
        self.exists = True
        cb(True, created)

    def resolve_output_sink(self, cb):
        cb("alsa_output.fake")


@pytest.fixture
def make(tmp_path):
    def _make(consent=None, exists=False):
        store = ConfigStore(tmp_path / "cfg")
        if consent is not None:
            store.save({CONSENT_KEY: consent})
        ctl = Controller(store)
        ctl.audio = FakeAudio(exists)
        ctl.events = []
        ctl.consent_needed.connect(lambda: ctl.events.append("consent_needed"))
        ctl.virtual_mic_changed.connect(lambda ok: ctl.events.append(("vmic", ok)))
        ctl.launched = []
        ctl._launch = lambda mode, sink, gen, source=None: ctl.launched.append((mode, sink))
        ctl._precheck = lambda: ""            # pula checagem de adb/scrcpy/celular
        return ctl
    return _make


def test_first_run_asks_permission_and_creates_nothing(make):
    ctl = make()
    ctl._on_probe(False)
    assert ctl.events.count("consent_needed") == 1
    assert ctl.audio.ensure_calls == 0
    assert ("vmic", False) in ctl.events


def test_existing_mic_is_reused_without_asking(make):
    ctl = make(exists=True)
    ctl._on_probe(True)
    assert "consent_needed" not in ctl.events
    assert ctl.audio.ensure_calls == 0
    assert ctl.virtual_mic_ready and ("vmic", True) in ctl.events


def test_accepting_creates_and_remembers(make, tmp_path):
    ctl = make()
    ctl._on_probe(False)
    ctl.set_consent(True)
    assert ctl.audio.ensure_calls == 1 and ctl.virtual_mic_ready
    assert ctl.events[-1] == ("vmic", True)
    assert ConfigStore(tmp_path / "cfg").load()[CONSENT_KEY] is True


def test_next_launch_after_accepting_creates_without_asking(make):
    ctl = make(consent=True)
    ctl._on_probe(False)
    assert "consent_needed" not in ctl.events
    assert ctl.audio.ensure_calls == 1


def test_declining_creates_nothing_and_is_remembered(make, tmp_path):
    ctl = make()
    ctl._on_probe(False)
    ctl.set_consent(False)
    assert ctl.audio.ensure_calls == 0 and not ctl.virtual_mic_ready
    assert ConfigStore(tmp_path / "cfg").load()[CONSENT_KEY] is False
    # próxima abertura: não pergunta de novo sozinho
    ctl2 = make(consent=False)
    ctl2._on_probe(False)
    assert "consent_needed" not in ctl2.events and ctl2.audio.ensure_calls == 0


def test_create_button_asks_when_no_permission_and_creates_when_allowed(make):
    ctl = make(consent=False)
    ctl.request_virtual_mic()
    assert ctl.events.count("consent_needed") == 1
    ctl2 = make(consent=True)
    ctl2.request_virtual_mic()
    assert ctl2.audio.ensure_calls == 1


def test_activating_mic_without_permission_asks_then_continues(make):
    ctl = make()
    ctl.request_mode(MODE_MIC)
    assert ctl.events.count("consent_needed") == 1
    assert ctl.launched == [] and not ctl.busy       # não ficou travado em "Aguarde…"
    ctl.set_consent(True)                            # usuário permite
    assert ctl.audio.ensure_calls >= 1               # criou (a 2ª chamada só revalida, sem recriar)
    assert ctl.launched == [(MODE_MIC, SINK_NAME)]   # e o modo pedido é ativado sozinho


def test_activating_mic_then_declining_does_not_launch(make):
    ctl = make()
    ctl.request_mode(MODE_MIC)
    ctl.set_consent(False)
    assert ctl.launched == [] and ctl.audio.ensure_calls == 0 and not ctl.busy


def test_activating_mic_with_existing_virtual_mic_needs_no_permission(make):
    ctl = make(exists=True)
    ctl.request_mode(MODE_MIC)
    assert "consent_needed" not in ctl.events
    assert ctl.launched == [(MODE_MIC, SINK_NAME)]
