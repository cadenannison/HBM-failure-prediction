mock_provider "aws" {}

variables {
  data_bucket_name = "panic-test-data"
}

run "all_four_users_are_administrators" {
  command = plan

  assert {
    condition = (
      aws_iam_group_policy_attachment.administrator.policy_arn == "arn:aws:iam::aws:policy/AdministratorAccess" &&
      aws_iam_group_policy_attachment.administrator.group == aws_iam_group.administrators.name &&
      aws_iam_group_membership.administrators.group == aws_iam_group.administrators.name &&
      toset(output.administrator_users) == toset(["panic-rj", "panic-caden", "panic-joe", "tesplin"])
    )
    error_message = "All four team users must belong to the group granting AWS AdministratorAccess."
  }

  assert {
    condition = alltrue([for document in values(output.user_policy_documents) :
      jsondecode(document).Statement[7].Effect == "Deny" &&
      jsondecode(document).Statement[7].Condition.BoolIfExists["aws:MultiFactorAuthPresent"] == "false"
    ])
    error_message = "Teammate administrator grants must retain the existing MFA guard."
  }
}

run "admin_membership_tracks_configured_users" {
  command = plan
  variables {
    teammate_user_names = {
      lead_ml = "panic-research"
      mlops   = "panic-operations"
      app     = "panic-application"
    }
    existing_admin_user_names = ["platform-owner"]
  }

  assert {
    condition     = toset(output.administrator_users) == toset(["panic-research", "panic-operations", "panic-application", "platform-owner"])
    error_message = "Administrator membership must follow configured usernames rather than hardcoded teammate names."
  }
}
