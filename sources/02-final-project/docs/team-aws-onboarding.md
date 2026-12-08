# PANIC team AWS onboarding

## Current access: all four users are administrators

The team access decision on December 1, 2026 grants `AdministratorAccess` to `panic-rj`, `panic-caden`, `panic-joe`, and the existing `tesplin` user through the Terraform-managed `panic-administrators` IAM group. Teammates keep their existing MFA requirement for direct access; this stack does not change `tesplin` credentials or MFA policies. All four can administer IAM and resources across the account, including deleting data and changing permissions. Administrators can also change the MFA guard itself.

The scoped project bundles and optional roles described below remain configured, but do not limit users' direct administrator permissions. Statements below about denied actions, ownership restrictions, and platform-only administration describe those scoped bundles only. Switching to an optional project role uses that role's narrower permissions. For administrator work, use the IAM user directly. Service execution-role boundaries still apply to those service roles.

Apply a fresh plan from `infra/iam` with `terraform plan "-out=admin-access.tfplan"` and `terraform apply admin-access.tfplan`. Check `terraform output administrator_users` after apply. The group includes all configured `teammate_user_names` plus `existing_admin_user_names` (default: `tesplin`); additional existing users are not created by this stack. The group membership is managed exclusively here. Do not apply an older saved plan to deploy this change.


Complete these steps after the platform owner confirms your IAM user is ready and privately sends you a temporary password. You do not need to create a personal AWS account or enter payment information.

Your username receives your assigned project permissions directly after signing in with MFA. No Switch Role step or access key is required. If you already changed your password and enrolled MFA, start at step 6.

## 1. Sign in

Open the [team AWS sign-in page](https://278634873542.signin.aws.amazon.com/console/) and use your assigned username and temporary password.

| Person | Username |
|---|---|
| RJ | `panic-rj` |
| Caden | `panic-caden` |
| Joe | `panic-joe` |

If AWS asks for an account ID, enter **`278634873542`**. Use **IAM user** sign-in. If your browser is already signed into another AWS identity, use a private/incognito window for setup.

## 2. Change your temporary password

AWS should prompt you to change your password on your first sign-in.

1. Enter your temporary password if requested.
2. Choose a new, unique password that meets the displayed requirements.
3. Confirm the new password and submit the change.
4. Save your password privately in your password manager.

If you cannot sign in or complete the required password change, contact the platform owner.

## 3. Open your security credentials

1. Select your username/account menu in the upper-right corner of the AWS console.
2. Choose **Security credentials** or **My security credentials**.
3. Find **Multi-factor authentication (MFA)** and select **Assign MFA device**.

Use your own security credentials page. You do not need access to the account's full IAM Users list.

## 4. Enroll an authenticator app

1. Enter your device name exactly as shown below.
2. Choose **Authenticator app**, then **Next**.
3. Open an authenticator app on your phone and add an account by scanning the QR code displayed by AWS. Select **Show QR code** if necessary.
4. Enter the current six-digit code from the app into **MFA code 1**.
5. Wait for the code to change, then enter the new code into **MFA code 2**. These must be two consecutive codes, not the same code twice.
6. Select **Add MFA** promptly and confirm the device appears as assigned.

| Person | MFA device name |
|---|---|
| RJ | `panic-rj-phone` |
| Caden | `panic-caden-phone` |
| Joe | `panic-joe-phone` |

These names match the permissions configured for your user. Keep your MFA app entry; you will need it for later sign-ins.

## 5. Sign out and sign back in with MFA

1. Sign out of AWS.
2. Return to the [team sign-in page](https://278634873542.signin.aws.amazon.com/console/).
3. Sign in with your username and new password.
4. When prompted, enter the current code from your authenticator app.

Signing back in is required so your session includes MFA authentication. Your assigned project permissions are now available directly under your username. Use account **`278634873542`** and Region **US East (N. Virginia), `us-east-1`** for project services.

## 6. Install the AWS CLI

Install [AWS CLI version 2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html). Version **2.32.0 or later** is required for browser-based login.

Open a local terminal and check:

```powershell
aws --version
```

The output should start with `aws-cli/2.` and show version 2.32.0 or later.

## 7. Log in from your local terminal

Run:

```powershell
aws login --profile panic --region us-east-1
```

Complete authentication in the browser using your assigned IAM username, password, and MFA. Select account `278634873542` if asked. You do not need to switch roles.

Return to your terminal when login completes. The profile name `panic` is a local label for your credentials; it is the same label each teammate can use on their own computer.

If you need to choose another browser or use a different device, run:

```powershell
aws login --profile panic --region us-east-1 --remote
```

Open the newly generated URL and follow the terminal's authorization-code instructions.

## 8. Verify your identity

Run:

```powershell
aws sts get-caller-identity --profile panic
```

The account must be **`278634873542`**. Your ARN should match your username:

| Person | Expected ARN |
|---|---|
| RJ | `arn:aws:iam::278634873542:user/panic-team/panic-rj` |
| Caden | `arn:aws:iam::278634873542:user/panic-team/panic-caden` |
| Joe | `arn:aws:iam::278634873542:user/panic-team/panic-joe` |

## 9. Run project commands locally

Add `--profile panic` to AWS commands:

```text
aws <service> <command> --profile panic
```

For Terraform or other tools that read `AWS_PROFILE`, set it in your current PowerShell terminal:

```powershell
$env:AWS_PROFILE = 'panic'
```

When your login session expires, authenticate again:

```powershell
aws login --profile panic --region us-east-1
```

To sign out of the local CLI profile:

```powershell
aws logout --profile panic
```

## If something does not work

- **User not found or temporary password rejected:** Confirm with the platform owner that your user and console password are ready.
- **MFA codes rejected:** Enable automatic date/time on your phone and retry with two fresh consecutive codes.
- **`aws login` is not recognized:** Check `aws --version`; install or update AWS CLI v2.32.0 or later and reopen your terminal.
- **Browser login reports an invalid request:** Cancel the attempt and generate a fresh link with the `--remote` command above. Confirm the account and username, complete MFA, and contact the platform owner if it still fails.
- **CLI uses an unexpected identity:** Run `aws configure list --profile panic` to check the credential source. Older static credentials in that profile can override login credentials; contact the platform owner to help migrate the profile. Do not share credential files or secret values.
- **Access denied in a project service:** Confirm MFA was used and run the identity check in step 8. Send the platform owner the task, caller ARN, and error message, including the action and resource if shown.
- **Lost phone/MFA device or forgotten password:** Contact the platform owner for recovery.

Keep passwords, MFA codes, QR codes, setup keys, and CLI authorization codes private. Do not post them in team chat, issues, screenshots, or the repository. Console and CLI project access use your username with MFA; no access keys or role switching are required.

## AWS references

- [MFA enrollment instructions](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_mfa_enable_virtual.html)
- [AWS CLI installation](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)
- [AWS CLI browser-based login](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html)
