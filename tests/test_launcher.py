"""Run with python3 -m unittest discover -s tests -v."""

import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader("launcher", str(ROOT / "recsys"))
spec = importlib.util.spec_from_loader(loader.name, loader)
launcher = importlib.util.module_from_spec(spec)
loader.exec_module(launcher)


class LauncherTest(unittest.TestCase):
    def test_readiness_retries_failed_command(self):
        failure = subprocess.CalledProcessError(1, ["redis-cli", "ping"])
        with patch.object(launcher.time, "sleep") as sleep, patch.object(
            launcher.subprocess, "check_output", side_effect=[failure, b"PONG"]
        ) as check:
            launcher.wait_ready("redis", lambda: check(["redis-cli", "ping"]) == b"PONG")
            sleep.assert_called_once_with(0.3)

    def test_config_preparation_removes_optional_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / "sample-data", root / "sample-data")
            repos = root / "repos"
            shutil.copytree(
                ROOT / "deploy/config",
                repos / "rs-engine/src/main/resources/movie-online",
            )
            with patch.object(launcher, "ROOT", root), patch.object(
                launcher, "WORK", root / ".runtime"
            ), patch.object(launcher, "REPOS", repos):
                launcher.prepare(build=False)
                config = json.loads(
                    next((root / ".runtime/config/chains").glob("*.json")).read_text()
                )
                recall = next(
                    p for p in config["processors"] if p["name"] == "recall_manager"
                )
                self.assertEqual(
                    ["redis_popularity"],
                    [s["name"] for s in recall["config"]["sources"]],
                )
                self.assertTrue((root / ".runtime/data/ratings.jsonl").is_file())

    def test_reused_pid_is_not_treated_as_owned_process(self):
        with patch.object(launcher, "identity", return_value="new start"):
            self.assertFalse(launcher.alive({"pid": 42, "start": "old start"}))

    def test_down_does_not_signal_reused_pid(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            state.write_text(json.dumps({"redis": {"pid": 42, "start": "old"}}))
            with patch.object(launcher, "STATE", state), patch.object(
                launcher, "identity", return_value="new"
            ), patch.object(launcher.os, "killpg") as kill:
                launcher.down()
                kill.assert_not_called()
                self.assertFalse(state.exists())

    def test_port_conflict_aborts_before_start(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "prediction").mkdir()
            (work / "prediction/prediction_server").touch()
            with patch.object(launcher, "WORK", work), patch.object(
                launcher, "require"
            ), patch.object(launcher, "states", return_value={}), patch.object(
                launcher, "tcp", return_value=True
            ), patch.object(
                launcher, "start"
            ) as start:
                with self.assertRaisesRegex(RuntimeError, "already occupied"):
                    launcher.local_up()
                start.assert_not_called()

    def test_port_override(self):
        with patch.dict(os.environ, {"RECSYS_ENGINE_PORT": "18080"}):
            self.assertEqual(18080, launcher.port("engine"))

    def test_docker_uses_isolated_project_name(self):
        with patch.dict(os.environ, {"RECSYS_PROJECT": "isolated-test"}), patch(
            "sys.argv", ["recsys", "docker", "check"]
        ), patch.object(launcher, "require"), patch.object(launcher, "run") as run:
            launcher.main()
            command = run.call_args.args[0]
            self.assertEqual("isolated-test", command[command.index("-p") + 1])
            self.assertEqual(["config", "--quiet"], command[-2:])

    def test_docker_up_reuses_existing_images(self):
        with patch("sys.argv", ["recsys", "docker", "up"]), patch.object(
            launcher, "require"
        ), patch.object(launcher, "run") as run, patch.object(launcher, "wait_ready"):
            launcher.main()
            self.assertEqual(["up", "-d"], run.call_args.args[0][-2:])

    def test_full_config_enables_all_sources(self):
        config = json.loads(
            (ROOT / "deploy/config/exp/default.parameters.json").read_text()
        )
        self.assertTrue(config["es_tag_enabled"])
        self.assertTrue(config["milvus_vector_enabled"])


if __name__ == "__main__":
    unittest.main()
