# Proxmox Infrastructure with Terragrunt

[Русский](README.ru.md) · [Infrastructure & Database Engineering Lab](https://github.com/stupnikovdaniil/infrastructure-lab)

Reusable VM provisioning for a personal Proxmox lab, using Terraform, Terragrunt and Vault. A shared module clones cloud-init templates; the directory hierarchy determines VM names, per-VM state locations and shared secret paths.

The repository contains 30 VM configurations for database, Kubernetes and supporting service environments. These are **VM provisioning definitions**: they do not install Greenplum, PostgreSQL, Kubernetes, MinIO or the other named applications inside guests.

## Architecture

```mermaid
flowchart LR
    A[VM directory] --> B[Terragrunt common.hcl]
    Y[Nearest vm-config.yaml] --> B
    M[vault-path.marker] --> B
    B --> T[Terraform VM module]
    V[Vault KV v2] --> T
    T --> P[Proxmox API]
    P --> C[Clone cloud-init template]
    T --> S[Separate local state per VM]
```

| Component | Responsibility |
| --- | --- |
| [live/common.hcl](live/common.hcl) | Resolve paths and inputs, generate providers, configure state |
| [modules/vm](modules/vm) | Clone a VM; configure CPU, memory, disks, network and cloud-init |
| `vm-config.yaml` | Non-secret settings for a VM or group |
| `vault-path.marker` | Select the group sharing cloud-init credentials |
| [modules/vault](modules/vault) | Optional standalone KV v2 reader; not used by the live VM hierarchy |
| [tests](tests) | Local output-security and Terragrunt configuration checks |

## Layout and path resolution

```text
live/
├── common.hcl
├── dev/
│   ├── gptest/               # Greenplum VM layout
│   │   ├── vault-path.marker
│   │   ├── vm-config.yaml
│   │   ├── master/terragrunt.hcl
│   │   └── segment/{1,2}/terragrunt.hcl
│   ├── ha-postgres/          # Database and balancer VM groups
│   ├── k8s/                 # Control, worker and balancer VM groups
│   ├── platform/            # MinIO and Spark VM groups
│   ├── guivm/
│   └── mattermost/
└── prod/jenkins-1/           # Environment label in the lab layout
modules/
├── vm/
└── vault/
```

For `live/dev/gptest/master`:

| Derived value | Result |
| --- | --- |
| VM name | `gptest-master` |
| YAML configuration | `live/dev/gptest/vm-config.yaml` |
| KV v2 mount | `secrets` |
| VM secret name | `vm/dev/gptest` |
| Proxmox API secret name | `vm/dev/proxmox` |
| State path | `live/dev/states/gptest-master.tfstate` |

The nearest `vault-path.marker` selects the secret group. Put it **below** `live/<environment>/`, such as `live/dev/gptest/`; a marker at the environment root is not supported by the current path expression. Without a marker, the VM directory itself supplies the secret path.

A local `vm-config.yaml` takes precedence over the nearest parent file. **Files are selected, not merged**: a local file must contain all required settings. An optional YAML `vm_name` overrides the Proxmox resource name; the state filename still uses the directory-derived name. Keep paths and names stable for existing VMs.

## Usage

### Prerequisites

- Terraform CLI and Terragrunt. Local checks were run with Terraform 1.16.3 and Terragrunt 0.77.22; other versions have not been verified here.
- A reachable Proxmox node, storage, bridge and an existing cloud-init VM template. Template names in this repository are lab-specific.
- A running Vault server with the `secrets` KV v2 mount, the records below, and a token with the required access.
- A local tunnel or equivalent service at `http://127.0.0.1:18200`, the Vault endpoint currently configured in `live/common.hcl`.

Generated providers use `telmate/proxmox` **3.0.1-rc8** and `hashicorp/vault` **>= 3.0.0**. Existing unit lock files record provider selections. Review provider upgrades explicitly; the Vault constraint currently has no upper bound.

### Configure a VM

Edit the nearest YAML file to match your host. Example:

```yaml
target_node: "pve"
template_name: "ubuntu-cloudinit-template"
vm_cores: 2
vm_memory: 4096
vm_disk_size: "20G"
vm_disk_storage: "local-lvm"
vm_net_bridge: "vmbr0"
vm_net_model: "virtio"
tags: "dev;app"
disks:
  - slot: scsi1
    size: 10G
```

The first five fields are required. Memory is specified in MiB. The module reserves `scsi0` for the system disk and `ide2` for cloud-init. Use distinct extra disk slots, excluding those two. The extra disk storage is the same as the system disk storage.

Populate Vault through your normal secret-management workflow; do not put real values into YAML or Git:

| Record inside `secrets` | Required keys |
| --- | --- |
| `vm/<environment>/proxmox` | `api_url`, `username`, `password` |
| Derived VM/group secret, e.g. `vm/dev/gptest` | `cloudinit_user`, `cloudinit_password`, `ssh_public_key` |

`ssh_public_key` must contain a public key. Static addressing can be supplied through the `ipconfig0` Terraform input in a unit's `inputs`; the default is `ip=dhcp`.

### Plan one VM

**Existing states need the [output migration](docs/security.md) before the first plan with this version.**

Read the token without placing it in shell history; this example uses Bash:

```bash
read -r -s -p 'Vault token: ' VAULT_TOKEN
printf '\n'
export VAULT_TOKEN
cd live/dev/gptest/master
terragrunt init
terragrunt plan
# After reviewing the plan:
terragrunt apply
unset VAULT_TOKEN
```

Apply changes from a single VM directory. Review resource replacement, disk and network changes before proceeding. `vm_name`, `vm_ip` and `vault_path` are the VM module's outputs; credentials are retrieved from Vault directly.

## Design decisions and limitations

- **One state per VM** keeps each apply scoped to one unit. The backend is local: there is no shared remote locking, managed backup or team workflow in this repository. Protect and back up state; do not run concurrent operations on it.
- **Path-derived names and secret groups** reduce repeated inputs. Renaming a directory can select a different state and Vault path; it is not an automatic infrastructure migration.
- **Shared YAML without overlays** keeps lookup simple. Different VM roles use separate complete configuration files.
- **Vault centralizes credentials**, but Terraform still stores retrieved values in state. Sensitive outputs are display controls. Read the [security and migration guide](docs/security.md).
- **Lab connection defaults:** Proxmox TLS certificate verification is currently disabled (`pm_tls_insecure = true`), and Vault uses loopback HTTP. Configure trusted TLS endpoints before adapting this to a shared or remote environment.
- The module ignores drift in `network` and `sshkeys`. Changes to those fields will not update an existing VM through this module; review that lifecycle rule before expecting network or SSH-key rotation.
- `modules/vm/templates/cloud-init.tpl` is an unused template. The active module passes cloud-init values directly to the Proxmox provider.

## Validation

```sh
terraform fmt -check -recursive modules migrations
python3 -m unittest discover -s tests -v
```

Python 3.10+ and Terraform are needed for output tests. With Terragrunt on `PATH`, the configuration test also renders all 30 VM units using a synthetic token, checks required inputs and verifies distinct state paths. Set `TERRAGRUNT_BIN` to use a binary outside `PATH`. Missing CLIs cause the corresponding tests to be skipped; read the test summary.

These checks do not deploy VMs, authenticate to Vault or verify provider/API compatibility. No live Proxmox deployment was performed as part of this review.
