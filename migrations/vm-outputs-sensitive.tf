# Temporary compatibility outputs for existing VM states only.
# Copy into modules/vm/legacy-outputs.tf, complete the first migration phase
# for every affected VM, then remove the temporary copy. See README.md.
output "vault_user" {
  value     = local.vault["cloudinit_user"]
  sensitive = true
}

output "vault_pass" {
  value     = local.vault["cloudinit_password"]
  sensitive = true
}

output "vault_key" {
  value     = local.vault["ssh_public_key"]
  sensitive = true
}
