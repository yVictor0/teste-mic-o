from mic_o.core.config import ConfigStore
from mic_o.infra import desktop


def test_config_roundtrip(tmp_path):
    s = ConfigStore(tmp_path / "cfg")
    assert s.load() == {}
    s.save({"last_device": "abc"})
    assert s.load() == {"last_device": "abc"}


def test_migrate_legacy(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    old = tmp_path / "android-audio-bridge"
    old.mkdir()
    (old / "config.json").write_text('{"last_ip": "1.2.3.4"}')
    s = ConfigStore()
    assert s.migrate_legacy() is True
    assert s.load() == {"last_ip": "1.2.3.4"}
    assert s.migrate_legacy() is False


def test_desktop_install_and_remove(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    files = desktop.install_desktop_entry("mic-o")
    entry = tmp_path / "applications" / "mic-o.desktop"
    text = entry.read_text()
    assert "Name=mic.o" in text and "Icon=mic-o" in text and "Exec=mic-o" in text
    assert (tmp_path / "icons" / "hicolor" / "256x256" / "apps" / "mic-o.png").exists()
    assert len(files) >= 9
    removed = desktop.uninstall_desktop_entry()
    assert not entry.exists() and len(removed) == len(files)
