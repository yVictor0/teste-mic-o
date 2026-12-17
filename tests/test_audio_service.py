"""Testa a lógica 'verificar -> criar -> reaproveitar' do microfone virtual com um runner falso."""
from mic_o.core.constants import SINK_NAME, SOURCE_NAME
from mic_o.services.audio import AudioService


class FakePactl:
    def __init__(self, sinks=(), sources=()):
        self.sinks, self.sources = list(sinks), list(sources)
        self.calls = []
        self.next_id = 100

    def __call__(self, program, args, callback, timeout_ms=0, env=None):
        self.calls.append(list(args))
        if args[:3] == ["list", "short", "sinks"]:
            out = "".join(f"{i}\t{n}\tx\ty\tz\n" for i, n in enumerate(self.sinks))
        elif args[:3] == ["list", "short", "sources"]:
            out = "".join(f"{i}\t{n}\tx\ty\tz\n" for i, n in enumerate(self.sources))
        elif args[0] == "load-module":
            if args[1] == "module-null-sink":
                self.sinks.append(SINK_NAME)
            else:
                self.sources.append(SOURCE_NAME)
            self.next_id += 1
            out = f"{self.next_id}\n"
        else:
            out = ""
        callback(0, out, "")

    def loaded(self):
        return [c[1] for c in self.calls if c[0] == "load-module"]


def run(fake):
    svc = AudioService(fake, lambda m: None)
    result = []
    svc.ensure_virtual_mic(lambda ok, created: result.append((ok, created)))
    return svc, result


def test_creates_everything_when_missing():
    fake = FakePactl()
    svc, result = run(fake)
    assert result == [(True, True)]
    assert fake.loaded() == ["module-null-sink", "module-remap-source"]
    assert len(svc.owned_modules) == 2


def test_reuses_when_already_present():
    fake = FakePactl(sinks=[SINK_NAME], sources=[SOURCE_NAME])
    svc, result = run(fake)
    assert result == [(True, False)]
    assert fake.loaded() == [] and svc.owned_modules == []


def test_creates_only_the_missing_source():
    fake = FakePactl(sinks=[SINK_NAME])
    svc, result = run(fake)
    assert result == [(True, True)]
    assert fake.loaded() == ["module-remap-source"]


def test_unload_only_owned_modules():
    fake = FakePactl()
    svc, _ = run(fake)
    calls = []
    svc.unload_owned(lambda prog, args: calls.append(args))
    assert calls == [["unload-module", "102"], ["unload-module", "101"]]
    assert svc.owned_modules == []


def test_failure_reports_not_ok():
    def broken(program, args, callback, timeout_ms=0, env=None):
        callback(1, "", "Connection refused")
    svc = AudioService(broken, lambda m: None)
    result = []
    svc.ensure_virtual_mic(lambda ok, created: result.append(ok))
    assert result == [False]
