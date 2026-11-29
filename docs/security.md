# Secrets and existing state

[Русский](security.ru.md) · [Overview](../README.md)

## Output contract

The VM module exports only `vm_name`, `vm_ip` and `vault_path`. It no longer exports cloud-init credentials through `vault_user`, `vault_pass` or `vault_key`. Consumers of those removed outputs must retrieve credentials directly from Vault. The SSH key used by the module is a **public** key.

The `vault_token` input is sensitive. The separate, optional `modules/vault` helper retains its `vm_config` output for callers, explicitly marked sensitive. The live VM hierarchy reads Vault directly and does not call that helper.

`sensitive` controls ordinary CLI display; it does not encrypt data. JSON/raw output modes and requests for a sensitive output by name can reveal its value. Vault data and cloud-init credentials remain in Terraform state and may occur in saved plans. Restrict access to state, plans and logs. Git ignores common state, plan, local variable and environment files; `.gitignore` cannot remove files already tracked or erase history.

Terragrunt configuration rendering can also expose `inputs.vault_token`. Use a synthetic token for inspection, as the tests do. Do not publish rendered configurations, debug logs or saved plans.

## Migrate existing VM outputs before planning

Directly removing old outputs can print their previous values in the plan diff. Before the first plan/apply using the updated VM module:

1. From the repository root, copy `migrations/vm-outputs-sensitive.tf` to `modules/vm/legacy-outputs.tf`. This temporary compatibility file marks the old outputs sensitive and is ignored by Git.
2. In **each VM directory with an old state**, run `terragrunt apply -refresh-only` and review the plan. Continue only after the sensitivity flags have been saved successfully in every affected state. This step requires access to Vault and Proxmox.
3. Remove the temporary `modules/vm/legacy-outputs.tf`. For each affected VM, run `terragrunt plan`. Confirm that the plan removes only outputs and makes no resource changes, then run `terragrunt apply` and review its plan again. The old values will now be redacted during removal.

New VMs do not need this migration. Leaving the temporary outputs in place makes their values available through JSON/raw output and state. This procedure does not clean previous logs; rotate any active password or token disclosed there.

## Local regression checks

```sh
python3 -m unittest discover -s tests -v
```

The output tests run Terraform with synthetic credentials, real output declarations and real variable declarations. External resources are replaced with local fixtures. They test ordinary and JSON output, input sensitivity, and the two-stage migration. They do not connect to Vault or Proxmox.
