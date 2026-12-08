# Keep administrator grants separate from the optional scoped project roles.
# Group membership avoids consuming another managed-policy slot on each user.
locals {
  administrator_user_names = setunion(toset(values(var.teammate_user_names)), var.existing_admin_user_names)
}

resource "aws_iam_group" "administrators" {
  name = "panic-administrators"
  path = "/panic-team/"
}

resource "aws_iam_group_policy_attachment" "administrator" {
  group      = aws_iam_group.administrators.name
  policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"
}

resource "aws_iam_group_membership" "administrators" {
  name  = "panic-administrators"
  group = aws_iam_group.administrators.name
  users = sort(tolist(local.administrator_user_names))

  # Install the existing MFA guard before granting teammate administrator access.
  depends_on = [aws_iam_user_policy.self_service]
}
