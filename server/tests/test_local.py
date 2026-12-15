from unittest.mock import Mock, patch

import pytest

from app.scripts import local


def test_local_start_rejects_remote_database(monkeypatch):
    monkeypatch.setattr(local, "dotenv_values", lambda _: {"DATABASE_URL": "postgresql://db.example.org/main"})
    with pytest.raises(SystemExit, match="DATABASE_URL"):
        local.main()


def test_local_pair_stops_worker_if_api_stops(monkeypatch):
    config = dict(DATABASE_URL="postgresql+asyncpg://localhost/interview", SANDBOX_BACKEND="docker",
                  LLM_PROVIDER="openai_compatible", LLM_BASE_URL="http://localhost:11434/v1", LLM_MODEL="local")
    monkeypatch.setattr(local, "dotenv_values", lambda _: config)
    worker = Mock()
    worker.poll.return_value = None
    api = Mock()
    api.poll.return_value = 1
    with (patch.object(local.socket, "socket"), patch.object(local.signal, "signal"),
          patch.object(local.subprocess, "run") as call, patch.object(local.subprocess, "Popen", side_effect=[worker, api]) as launch):
        with pytest.raises(SystemExit, match="Остановился"):
            local.main()
    assert len(call.call_args_list) == 3
    assert launch.call_args_list[0].args[0][-1] == "app.worker"
    assert "uvicorn" in launch.call_args_list[1].args[0]
    assert all(c.kwargs["env"]["DATABASE_URL"] == config["DATABASE_URL"] for c in launch.call_args_list)
    worker.terminate.assert_called_once()
    worker.wait.assert_called_once()
