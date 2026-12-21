"""Exercise output redaction with Terraform, without Vault or Proxmox access.

Only external data/resource references are replaced by fixed local values;
output declarations and the VM variable declarations come from the real modules.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CREDENTIALS = {
    "cloudinit_user": "fixture-cloudinit-user",
    "cloudinit_password": "fixture-cloudinit-password",
    "ssh_public_key": "ssh-ed25519 fixture-public-key",
}


def evaluate_outputs(outputs, variables="", probe="", legacy_outputs=None,
                     migration_outputs=""):
    with tempfile.TemporaryDirectory(prefix="terraform-output-security-") as folder:
        directory = Path(folder)
        config = directory / "vm-config.yaml"
        config.write_text("vm_name: fixture-vm\n")
        configuration = (
            "locals {\n"
            '  config = { vm_name = "fixture-vm" }\n'
            f"  vault = sensitive({json.dumps(CREDENTIALS)})\n"
            '  fixture_ipv4 = "192.0.2.10"\n'
            "}\n"
            'resource "terraform_data" "fixture" { input = "fixture-vm" }\n'
            + variables + "\n" + outputs + "\n" + probe
        )
        arguments = []
        if variables:
            inputs = {
                "env": "test",
                "vm_name": "fixture-vm",
                "vm_config_file": str(config),
                "vault_path": "vm/test/fixture",
                "vault_token": "fixture-vault-token",
            }
            (directory / "inputs.tfvars.json").write_text(json.dumps(inputs))
            arguments = ["-var-file=inputs.tfvars.json"]
        environment = {
            key: value for key, value in os.environ.items()
            if not key.startswith("TF_")
        }
        environment.update(TF_IN_AUTOMATION="1", CHECKPOINT_DISABLE="1")

        def terraform(*arguments):
            result = subprocess.run(
                ["terraform", *arguments], cwd=directory, env=environment,
                capture_output=True, text=True, timeout=60,
            )
            if result.returncode:
                raise AssertionError(result.stdout + result.stderr)
            return result.stdout + result.stderr

        current = directory / "main.tf"
        current.write_text(configuration + (legacy_outputs or ""))
        terraform("init", "-backend=false", "-input=false", "-no-color")
        migration_output = ""
        if legacy_outputs:
            # Seed old nonsensitive outputs, then perform both migration phases.
            terraform("apply", "-auto-approve", "-input=false", "-no-color",
                      *arguments)
            current.write_text(configuration + migration_outputs)
            migration_output = terraform(
                "apply", "-refresh-only", "-auto-approve", "-input=false",
                "-no-color", *arguments,
            )
            current.write_text(configuration)
        apply_output = terraform(
            "apply", "-auto-approve", "-input=false", "-no-color", *arguments,
        )
        return migration_output + apply_output, terraform("output", "-no-color"), json.loads(
            terraform("output", "-json")
        )


@unittest.skipUnless(shutil.which("terraform"), "Terraform CLI is required")
class VMOutputSecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        outputs = (ROOT / "modules/vm/outputs.tf").read_text().replace(
            "proxmox_vm_qemu.vm.default_ipv4_address", "local.fixture_ipv4",
        )
        variables = (ROOT / "modules/vm/variables.tf").read_text()
        cls.apply_output, cls.cli_output, cls.outputs = evaluate_outputs(
            outputs, variables,
            'output "token_is_sensitive" { value = issensitive(var.vault_token) }',
        )

    def test_vm_credentials_are_not_exported_in_cli_or_json(self):
        for value in CREDENTIALS.values():
            with self.subTest(credential=value):
                self.assertNotIn(value, self.apply_output)
                self.assertNotIn(value, self.cli_output)
                self.assertNotIn(value, json.dumps(self.outputs))
        self.assertEqual(self.outputs["vm_name"]["value"], "fixture-vm")
        self.assertEqual(self.outputs["vm_ip"]["value"], "192.0.2.10")

    def test_vault_token_retains_sensitive_classification(self):
        self.assertTrue(self.outputs["token_is_sensitive"]["value"])

    def test_legacy_outputs_are_redacted_before_removal(self):
        outputs = (ROOT / "modules/vm/outputs.tf").read_text().replace(
            "proxmox_vm_qemu.vm.default_ipv4_address", "local.fixture_ipv4",
        )
        legacy = '\n'.join(
            f'output "{name}" {{ value = nonsensitive(local.vault["{key}"]) }}'
            for name, key in [
                ("vault_user", "cloudinit_user"),
                ("vault_pass", "cloudinit_password"),
                ("vault_key", "ssh_public_key"),
            ]
        )
        bridge = ROOT / "migrations/vm-outputs-sensitive.tf"
        migration = bridge.read_text() if bridge.exists() else ""
        apply_output, cli_output, result = evaluate_outputs(
            outputs, (ROOT / "modules/vm/variables.tf").read_text(),
            legacy_outputs=legacy, migration_outputs=migration,
        )
        for value in CREDENTIALS.values():
            self.assertNotIn(value, apply_output)
            self.assertNotIn(value, cli_output)
            self.assertNotIn(value, json.dumps(result))


@unittest.skipUnless(shutil.which("terraform"), "Terraform CLI is required")
class VaultOutputSecurityTests(unittest.TestCase):
    def test_secret_module_output_is_redacted_but_available_to_consumers(self):
        source = (ROOT / "modules/vault/data.tf").read_text()
        outputs = source[source.index('output "vm_config"'):].replace(
            "data.vault_kv_secret_v2.vm_config.data", "local.vault",
        )
        apply_output, cli_output, outputs = evaluate_outputs(outputs)
        for value in CREDENTIALS.values():
            self.assertNotIn(value, apply_output)
            self.assertNotIn(value, cli_output)
        self.assertTrue(outputs["vm_config"]["sensitive"])
        self.assertEqual(outputs["vm_config"]["value"], CREDENTIALS)


if __name__ == "__main__":
    unittest.main()
