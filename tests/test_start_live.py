import start_live
import config.settings
import data.mt5_loader


def test_launch_mt5_terminal_starts_configured_executable_when_closed(monkeypatch, tmp_path):
    executable = tmp_path / "terminal64.exe"
    executable.touch()
    calls = []

    monkeypatch.setattr(config.settings, "MT5_PATH", str(executable))
    monkeypatch.setattr(data.mt5_loader, "_terminal_process_running", lambda: False)
    monkeypatch.setattr(start_live.subprocess, "Popen", lambda args, **kwargs: calls.append(args))

    start_live._launch_mt5_terminal()

    assert calls == [[str(executable)]]
