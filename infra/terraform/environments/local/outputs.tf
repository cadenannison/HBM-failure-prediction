output "bucket" {
  value = module.storage.bucket
}

output "audit_table" {
  value = module.storage.audit_table
}

output "roles" {
  value = sort(keys(module.iam.role_arns))
}
