resource "aws_iam_user" "teammate" {
  for_each      = var.teammate_user_names
  name          = each.value
  path          = "/panic-team/"
  force_destroy = false
  tags          = { Owner = each.key }

  lifecycle {
    precondition {
      condition     = length([for key in keys(local.policy_documents) : key if startswith(key, "${each.key}/")]) <= 10
      error_message = "This user exceeds the default 10 managed-policy attachments."
    }
  }
}

locals {
  user_policy_documents = { for owner, name in var.teammate_user_names : owner => jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid = "ViewCredentialSetup", Effect = "Allow", Action = ["iam:GetAccountPasswordPolicy", "iam:ListVirtualMFADevices"], Resource = ["*"]
      },
      {
        # Permit first-login password replacement and MFA enrollment without
        # granting any project-resource access before MFA is configured.
        Sid      = "OwnPasswordAndMFAEnrollment", Effect = "Allow",
        Action   = ["iam:GetUser", "iam:ChangePassword", "iam:GetMFADevice", "iam:ListMFADevices", "iam:EnableMFADevice", "iam:ResyncMFADevice"],
        Resource = [local.user_arns[owner]]
      },
      {
        Sid      = "OwnVirtualMFADevices", Effect = "Allow", Action = ["iam:CreateVirtualMFADevice", "iam:DeleteVirtualMFADevice"],
        Resource = ["arn:aws:iam::${var.host_account_id}:mfa/${name}", "arn:aws:iam::${var.host_account_id}:mfa/${name}-*"]
      },
      {
        Sid       = "ManageOwnCredentialsAfterMFA", Effect = "Allow",
        Action    = ["iam:DeactivateMFADevice", "iam:CreateAccessKey", "iam:DeleteAccessKey", "iam:ListAccessKeys", "iam:UpdateAccessKey"],
        Resource  = [local.user_arns[owner]],
        Condition = { Bool = { "aws:MultiFactorAuthPresent" = "true" } }
      },
      {
        Sid       = "AssumeAssignedProjectRole", Effect = "Allow", Action = ["sts:AssumeRole"], Resource = [local.role_arns[owner]],
        Condition = { Bool = { "aws:MultiFactorAuthPresent" = "true" } }
      },
      {
        Sid       = "AuthorizeLocalDevelopmentAfterMFA", Effect = "Allow", Action = ["signin:AuthorizeOAuth2Access"],
        Resource  = ["arn:aws:signin:*:*:oauth2/public-client/*"],
        Condition = { Bool = { "aws:MultiFactorAuthPresent" = "true" } }
      },
      {
        # Token exchange/refresh follows MFA-protected authorization and may
        # not carry the browser's MFA context itself.
        Sid      = "ExchangeLocalDevelopmentTokens", Effect = "Allow", Action = ["signin:CreateOAuth2Token"],
        Resource = ["arn:aws:signin:*:*:oauth2/public-client/*"]
      },
      {
        # Exceptions grant nothing: the scoped allows above still control
        # onboarding, and OAuth authorization explicitly requires MFA.
        Sid = "DenyProjectAccessWithoutMFA", Effect = "Deny",
        NotAction = [
          "iam:GetAccountPasswordPolicy", "iam:ListVirtualMFADevices", "iam:GetUser", "iam:ChangePassword",
          "iam:GetMFADevice", "iam:ListMFADevices", "iam:EnableMFADevice", "iam:ResyncMFADevice",
          "iam:CreateVirtualMFADevice", "iam:DeleteVirtualMFADevice", "sts:GetSessionToken",
          "signin:Authenticate", "signin:AuthorizeOAuth2Access", "signin:CreateOAuth2Token"
        ],
        Resource  = ["*"],
        Condition = { BoolIfExists = { "aws:MultiFactorAuthPresent" = "false" } }
      }
    ]
  }) }
}

resource "aws_iam_user_policy" "self_service" {
  for_each = var.teammate_user_names
  name     = "panic-self-service-and-assume-role"
  user     = aws_iam_user.teammate[each.key].name
  policy   = local.user_policy_documents[each.key]

  lifecycle {
    precondition {
      condition     = length(each.value) <= 2048
      error_message = "User inline policies must fit IAM's 2,048-character aggregate limit."
    }
  }
}

resource "aws_iam_user_policy_attachment" "project" {
  for_each   = local.policy_documents
  user       = aws_iam_user.teammate[split("/", each.key)[0]].name
  policy_arn = aws_iam_policy.project[each.key].arn
  # Install the MFA guard before granting direct project permissions.
  depends_on = [aws_iam_user_policy.self_service, data.aws_iam_role.execution, aws_iam_policy.execution_boundary]
}

# Console passwords are set privately by the administrator after apply, with
# password reset required. Do not add login-profile/access-key resources here:
# generated credentials would be persisted in Terraform state. Teammates enroll
# their own MFA and can create their own CLI key only in an MFA-authenticated
# user session. Direct project access requires MFA; role switching is optional.
