# outputs.tf
output "vm_name" {
  value = local.config.vm_name
}

output "vm_ip" {
  value = proxmox_vm_qemu.vm.default_ipv4_address
}

output "vault_path" {
  value = var.vault_path
}
