# Evidence

Outputs saved as proof, the class's pattern (`docs/labN-*-output.txt`). How to produce each one:
[runbook.md](../runbook.md#capture-evidence-verify-apply-teardown).

| File | From |
|---|---|
| `final-plan-output.txt`, `final-apply-output.txt` | `infra\terraform\tf.ps1 plan` / `apply` |
| `final-verify-running.txt` | `python scripts\verify.py --expect running` |
| `final-teardown-output.txt` | `infra\teardown.ps1` |
| `final-verify-paused.txt` | `python scripts\verify.py --expect paused` |
| `final-localstack-output.txt` | `scripts\validate-local.ps1` (Terraform against LocalStack, no AWS) |
| `final-leak-audit.txt` | `python ml/leak_audit.py` (the test set is unseen; how much the numbers depend on the split) |
| `final-cicd-run.txt` | the CodeBuild log of a green `panic-ci` run (CodePipeline `panic-cicd`) |
| drill files | the failure drills in `docs/testing-guide.md`, Level 4 |
