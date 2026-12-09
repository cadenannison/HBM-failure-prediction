# PANIC IAM: one role per component, each with one customer-managed least-privilege policy.
# The policy and trust documents are the JSON files in infra/iam/ (also checked by tests/test_infra.py), so
# Terraform and the tests read the same source of truth.

variable "policy_dir" {
  type        = string
  description = "Folder with the *-trust.json and *-policy.json documents (infra/iam)."
}

variable "roles" {
  description = "Role name => trust document, policy document and optional descriptions."
  type = map(object({
    trust              = string
    policy             = string
    description        = optional(string)
    policy_description = optional(string)
  }))
}

resource "aws_iam_role" "this" {
  for_each           = var.roles
  name               = each.key
  description        = each.value.description
  assume_role_policy = file("${var.policy_dir}/${each.value.trust}")
}

resource "aws_iam_policy" "this" {
  for_each    = var.roles
  name        = each.key
  description = each.value.policy_description
  policy      = file("${var.policy_dir}/${each.value.policy}")
}

resource "aws_iam_role_policy_attachment" "this" {
  for_each   = var.roles
  role       = aws_iam_role.this[each.key].name
  policy_arn = aws_iam_policy.this[each.key].arn
}

output "role_arns" {
  value = { for name, role in aws_iam_role.this : name => role.arn }
}
