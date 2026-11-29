"""Render the real Terragrunt hierarchy with a synthetic token, without init/plan."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
TERRAGRUNT = os.environ.get("TERRAGRUNT_BIN", "terragrunt")


@unittest.skipUnless(shutil.which(TERRAGRUNT) and shutil.which("terraform"),
                     "Terragrunt and Terraform CLIs are required")
class TerragruntConfigTests(unittest.TestCase):
    def test_every_unit_resolves_inputs_config_and_isolated_state(self):
        with tempfile.TemporaryDirectory(prefix="terragrunt-config-") as folder:
            checkout = Path(folder).resolve()
            shutil.copytree(ROOT / "live", checkout / "live", ignore=shutil.ignore_patterns(
                ".terragrunt-cache", ".terraform", "states", "*.tfstate*",
            ))
            # No inherited tokens, CLI arguments, hooks or auth commands.
            environment = {"PATH": os.environ["PATH"], "HOME": folder,
                           "VAULT_TOKEN": "fixture-vault-token", "CHECKPOINT_DISABLE": "1"}
            states = set()
            for unit in sorted((checkout / "live").rglob("terragrunt.hcl")):
                relative = unit.parent.relative_to(checkout / "live")
                with self.subTest(unit=str(relative)):
                    rendered = checkout / "rendered.json"
                    rendered.unlink(missing_ok=True)
                    result = subprocess.run([
                        TERRAGRUNT, "render-json", "--tf-path", shutil.which("terraform"),
                        "--disable-dependent-modules", "--out", str(rendered), "--no-color",
                    ], cwd=unit.parent, env=environment, text=True, capture_output=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    # v0.77 can return success even after an input decoding error.
                    self.assertNotIn("ERROR", result.stderr, result.stderr)
                    config = json.loads(rendered.read_text())
                    inputs = config["inputs"]
                    self.assertEqual(inputs["env"], relative.parts[0])
                    self.assertTrue(Path(inputs["vm_config_file"]).is_file())
                    self.assertTrue(inputs["vault_path"].startswith(f"vm/{relative.parts[0]}/"))
                    state = config["remote_state"]["config"]["path"]
                    self.assertNotIn(state, states, "VM units must not share state")
                    states.add(state)
                    if str(relative) == "dev/gptest/master":
                        self.assertEqual(inputs["vm_name"], "gptest-master")
                        self.assertEqual(inputs["vault_path"], "vm/dev/gptest")
                        self.assertEqual(Path(inputs["vm_config_file"]),
                                         checkout / "live/dev/gptest/vm-config.yaml")
                        self.assertEqual(Path(state), checkout / "live/dev/states/gptest-master.tfstate")
                    if str(relative) == "prod/jenkins-1":
                        self.assertEqual(inputs["vault_path"], "vm/prod/jenkins-1")


if __name__ == "__main__":
    unittest.main()
