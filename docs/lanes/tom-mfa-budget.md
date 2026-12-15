# Tom: MFA verification and budget handoff

Read-only checks performed on December 15, 2026 UTC (December 14 in Denver),
using AWS CLI v2 with profile `rjs-panic`. STS confirmed account `701145280839`
and caller `PANIC-TOM`. No IAM, Budget, subscription or other cloud resource was
created, updated or deleted.

## MFA enrollment

| Identity | Enrolled MFA device |
|---|---|
| Root | Yes (`GetAccountSummary.AccountMFAEnabled = 1`) |
| PANIC-TOM | Yes |
| PANIC-RJ | Yes |
| PANIC-CADEN | No |
| PANIC-JOE | No |
| cs401r-lab | No |
| RJ | No |

Evidence came from `iam list-users`, `iam list-mfa-devices` for each listed user
and `iam get-account-summary`. Device serials and credentials are not stored here.
`RJ` and `PANIC-RJ` are separate IAM users.

Enrollment and enforcement are separate. The four PANIC users inherit
`AdministratorAccess` from `PANIC_GENTLEMEN`; `RJ` inherits it from `Admins`;
`cs401r-lab` has it directly. The inspected user/group detail contained no inline
MFA-deny policy or permissions boundary. Their other attached user policy was
`IAMUserChangePassword`. These inspected policies do not establish an MFA
requirement. Organization/session/resource policies were not comprehensively
audited; this is not a proof of every possible authorization path.

AWS documents root MFA separately from IAM-user MFA; root enrollment does not
enable it for IAM users:
[IAM MFA documentation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_mfa.html).
Requiring MFA for API access uses policy conditions:
[MFA condition key](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_condition-keys.html#condition-keys-multifactorauthpresent).

Tom's instruction is to retain permissions. Enrollment of the four users above
remains a human task. No user/group/role policy, credential or device was changed.

## Budget verified

`budgets describe-budgets`, `describe-notifications-for-budget` and
`describe-subscribers-for-notification` returned:

| Setting | Existing live configuration |
|---|---|
| Budget | `panic-monthly` |
| Limit | USD 25 per month |
| Scope | No project filter returned; account-wide budget |
| Actual-spend alert | Greater than 80% of budget |
| Forecast alert | Greater than 100% of budget |
| Existing recipients | RJ only, for both notifications |
| Last reported actual spend | USD 0.175 |
| Last reported forecast spend | USD 0.347 |
| Budget's spend update timestamp | `2026-12-14T15:37:13.552000-07:00` |

These spend values are the Budget API's recorded snapshot, not real-time charges
or a guarantee of the final bill. An unrelated budget named `Money is being
spent` also exists and was left untouched.

Tom supplied the two requested recipient addresses. They are stored only in the
git-ignored `infra/terraform/environments/dev/local.auto.tfvars` as
`budget_alert_emails`. No subscription has been sent or changed by preparing
that local file. It does not change the operational SNS `alert_emails` list.

## Human application and verification

1. Verify the host identity with `aws sts get-caller-identity --profile rjs-panic`:
   expect account `701145280839`.
2. Set `PANIC_AWS_PROFILE=rjs-panic` in the operator's shell. Ensure `aws` resolves
   to CLI v2; this workstation's PATH currently resolves to CLI v1 first.
3. Review the local budget recipient list and preserve the operator's existing
   local settings, especially `alert_emails`; the new file configures only budget
   recipients. Run the normal host Terraform plan
   through `infra/terraform/tf.ps1`; the plan includes other uncommitted pipeline
   work in this checkout, so review the entire change set. Deploy the updated
   Clean/Prep definition and source bundle before training, and review the
   cleaning report for the excluded server observation.
4. A person applies the reviewed plan. The repository permits this agent only
   read-only AWS access; no live apply or email subscription update was executed.
5. Inspect subscribers for both `panic-monthly` notifications: expect both Tom
   and RJ. Verify the local recipients file stays ignored and uncommitted.
6. Have Caden, Joe and the owners of the two other IAM users enroll MFA; then
   repeat the enrollment reads. Preserve permissions unless Tom authorizes a
   separate policy change.

Permanent teardown, architecture changes and feedback training are excluded by
Tom's instruction. Existing pause/resume scripts are retained.
