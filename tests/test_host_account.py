"""PANIC lives in RJ's account and Terraform can build it from an empty one (ADR 2026-12-10-rj-host-account-terraform).

Text checks only, like tests/test_ops_scripts.py: no AWS and no terraform binary needed.
"""
import json
import re

from conftest import ROOT, load

HOST = "701145280839"
OLD = "278634873542"
BUCKET = f"panic-dev-data-{HOST}"
TF = ROOT / "infra" / "terraform"
DEV = TF / "environments" / "dev"

# What runs or deploys. History (infra/01 to 11, infra/sagemaker), docs and test fixtures may name the old account.
LIVE = ["lambdas/**/*.py", "app/*.py", "glue/*.py", "ml/*.py", "ml/pipeline.json", "monitoring/*.py", "reliability/*.py",
        "statemachine/*.json", "infra/iam/*.json", "infra/featurestore/*.json", "infra/glue/*.json",
        "infra/monitoring/**/*.json", "infra/scheduler/*.json", "infra/ci/*.yml", "infra/rebuild.ps1",
        "infra/iam/terraform.tfvars.example",
        "infra/teardown.ps1", "infra/train.ps1", "infra/terraform/**/*.tf", "infra/terraform/**/*.tfvars",
        "infra/terraform/**/*.ps1", "infra/terraform/**/*.sh"]


def text(path):
    return path.read_text(encoding="utf-8")


def code_lines(path):
    """Lines that are not comments (HCL, PowerShell and YAML all use #)."""
    return [line for line in text(path).splitlines() if not line.lstrip().startswith(("#", "//"))]


def live_files():
    files = sorted({p for pattern in LIVE for p in ROOT.glob(pattern) if p.is_file() and ".terraform" not in p.parts})
    assert len(files) > 60  # the globs still find the system
    return files


def test_nothing_that_runs_or_deploys_names_the_old_account():
    stale = [str(p.relative_to(ROOT)) for p in live_files() if any(OLD in line for line in code_lines(p))]
    assert stale == []


def test_every_account_id_in_the_system_is_the_host():
    ids = {}
    for path in live_files():
        for found in re.findall(r"(?<![0-9])[0-9]{12}(?![0-9])", "\n".join(code_lines(path))):
            ids.setdefault(found, set()).add(str(path.relative_to(ROOT)))
    ids.pop("683313688378", None)  # AWS's own account for the SageMaker XGBoost image in us-east-1
    ids.pop("111122223333", None)  # infra/iam/tests: a vendor image repository in another account
    assert set(ids) == {HOST}, ids


def test_the_state_bucket_and_backend_are_in_the_host_account():
    assert f'bucket = "panic-tfstate-{HOST}"' in text(TF / "bootstrap" / "main.tf")
    backend = re.search(r'backend "s3" \{(.*?)\n  \}', text(DEV / "versions.tf"), re.S).group(1)
    assert f'"panic-tfstate-{HOST}"' in backend and re.search(r"use_lockfile\s*=\s*true", backend)


def test_a_fresh_account_builds_instead_of_adopting():
    variables = text(DEV / "variables.tf")
    adopt = re.search(r'variable "adopt_existing_stack" \{(.*?)\n\}', variables, re.S).group(1)
    assert re.search(r"default\s*=\s*false", adopt)
    imports = text(DEV / "imports.tf")
    blocks = re.findall(r"^import \{(.*?)^\}", imports, re.S | re.M)
    assert len(blocks) >= 15
    for block in blocks:  # every import is skipped unless adopt_existing_stack = true
        assert "for_each" in block and ("local.adopt" in block or "var.adopt_existing_stack" in block), block
    assert "!var.adopt_existing_stack ||" in text(DEV / "main.tf")  # the API ids check only matters when adopting


def test_a_paused_or_untrained_stack_has_no_models_to_point_at():
    ml = text(TF / "modules" / "ml" / "main.tf")
    assert "if !var.paused || (var.demo_endpoint && k == local.demo_key)" in ml  # paused: only the demo's config
    for resource in ("aws_sagemaker_model", "aws_sagemaker_endpoint_configuration"):
        body = re.search(rf'resource "{resource}" "this" \{{(.*?)\n\}}', ml, re.S).group(1)
        assert "for_each" in body and "local.serving" in body, resource
    tfvars = text(DEV / "terraform.tfvars")
    assert "(var.paused && !var.demo_endpoint) || alltrue" in text(DEV / "variables.tf")  # serving needs thresholds
    # The committed state follows the same rule (it used to pin the Dec 10 state, paused with the demo off, which
    # broke as soon as v1 was trained and approved): whatever serves, unpaused or the demo endpoint, serves the live
    # version on its real thresholds from training. Paused with the demo off, nothing serves.
    def on(name):
        return re.search(rf"(?m)^{name}\s*=\s*(true|false)\s*$", tfvars).group(1) == "true"
    live = re.search(r"(?m)^live_model_version\s*=\s*(\d+)", tfvars).group(1)
    block = re.search(rf'(?m)^\s*"{live}"\s*=\s*\{{([^}}]*)\}}', tfvars)
    thresholds = {k: float(v) for k, v in re.findall(r"(\w+)\s*=\s*([\d.]+)", block.group(1))} if block else {}
    if not on("paused") or on("demo_endpoint"):
        assert set(thresholds) == {"row", "col", "bank"}, f"version {live} serves without thresholds: {thresholds}"
        assert all(0 < t < 1 for t in thresholds.values()), f"version {live} serves on placeholder thresholds: {thresholds}"


def test_terraform_uploads_what_a_fresh_account_is_missing():
    data = text(TF / "modules" / "data" / "main.tf")
    make = load("ml/make_pipeline.py", "panic_make_pipeline_host")
    prefix = make.TRAIN_DATA.removeprefix(f"s3://{BUCKET}/")
    assert f'key          = "{prefix}${{each.key}}"' in data  # training data where the pipeline reads it
    train = sorted(p.name for p in (ROOT / "sources" / "03-dataset" / "calchas-data" / "processed_data").glob("*.csv"))
    assert train == sorted(f"data_for_{lv}-level_prediction.csv" for lv in make.LEVELS)
    assert 'key          = "simulation/pool/${each.key}"' in data  # the replay pool the simulator Lambda reads
    assert re.search(r'pool_dir\s*=\s*"\$\{local\.repo_root\}/build/pool"', text(DEV / "main.tf"))
    monitoring = text(TF / "modules" / "monitoring" / "main.tf")
    assert 'resource "aws_sns_topic_subscription" "alerts"' in monitoring and 'protocol  = "email"' in monitoring


def test_alarms_email_the_topic_terraform_creates():
    for path in sorted((ROOT / "infra" / "monitoring" / "alarms").glob("*.json")):
        actions = json.loads(text(path))["AlarmActions"]
        assert actions == [f"arn:aws:sns:us-east-1:{HOST}:panic-alerts"], path.name
    assert 'name = "panic-alerts"' in text(TF / "modules" / "monitoring" / "main.tf")


def test_the_deployed_pipeline_keeps_lineage_and_mlflow():
    committed = text(ROOT / "ml" / "pipeline.json")
    for placeholder in ("__MLFLOW_TRACKING_URI__", "__GIT_COMMIT__", "__DEFINITION_BUILT_UTC__"):
        assert placeholder in committed
        assert placeholder in text(TF / "modules" / "ml" / "main.tf")  # Terraform replaces each one
    tf_ps1 = text(TF / "tf.ps1")
    assert "$env:TF_VAR_git_commit =" in tf_ps1 and "$env:TF_VAR_git_commit_time =" in tf_ps1
    assert "-dirty" in tf_ps1  # approve.py refuses a version trained from uncommitted code


def test_live_endpoints_fit_a_new_accounts_serverless_quota():
    tfvars = text(DEV / "terraform.tfvars")
    concurrency = int(re.search(r"(?m)^endpoint_max_concurrency\s*=\s*(\d+)", tfvars).group(1))
    served = re.search(r"(?m)^\s*levels\s*=\s*\[(.*?)\]", text(DEV / "main.tf")).group(1)
    endpoints = len(re.findall(r'"(\w+)"', served)) + 1  # the live levels plus panic-bank-demo
    assert endpoints * concurrency <= 10  # the cap can be 10 across all serverless endpoints


def test_the_training_script_never_approves_and_runs_the_terraform_pipeline():
    train = text(ROOT / "infra" / "train.ps1")
    assert "update-model-package" not in train and "Approved" not in train
    assert '$Pipeline = "panic-training"' in train
    assert re.search(r'pipeline_name\s*=\s*"panic-training"', text(TF / "modules" / "ml" / "main.tf"))
    assert "train.py tracking.py" in train  # the same package the Train workflow builds
    assert "train.py tracking.py" in text(ROOT / "infra" / "ci" / "train.yml")
    assert f'$Account = "{HOST}"' in train and "get-caller-identity" in train  # stops in the wrong account


def test_team_iam_example_targets_the_host_account():
    example = text(ROOT / "infra" / "iam" / "terraform.tfvars.example")
    assert f'host_account_id  = "{HOST}"' in example
    assert f'data_bucket_name = "{BUCKET}"' in example  # the bucket infra/terraform creates
    names = re.search(r"(?m)^existing_admin_user_names\s*=\s*\[(.*?)\]", example).group(1)
    assert "tesplin" not in names  # a user in the old account only


def test_the_training_script_is_safe_to_run_on_windows_powershell():
    raw = (ROOT / "infra" / "train.ps1").read_bytes()
    raw.decode("ascii")  # Windows PowerShell 5.1 reads a file without a byte-order mark as ANSI
    for word in ("terraform destroy", "s3 rm", "s3 rb", "delete-", "Remove-Item", "&&"):
        assert word not in raw.decode("ascii"), word  # it only uploads code and starts and reads the pipeline


def test_the_demo_apps_predict_route_is_part_of_the_one_stack():
    """Joe's POST /predict (Dec 10) moved from its own Terraform root, which named the old account's API id."""
    assert not (ROOT / "infra" / "prediction").exists()
    api, predict, ml = (text(TF / "modules" / m / "main.tf") for m in ("api", "predict", "ml"))
    assert '"POST /predict"   = "predict"' in api and "predict = var.predict_function_arn" in api
    assert 'source_file = "${var.repo_root}/lambdas/predict/app.py"' in predict
    for env in ("ENDPOINT_NAME", "FEATURE_NAMES", "MODEL_VERSION", "THRESHOLD"):  # what lambdas/predict/app.py reads
        assert re.search(rf"{env}\s+=", predict) and f'os.environ["{env}"]' in text(ROOT / "lambdas" / "predict" / "app.py")
    main = text(DEV / "main.tf")
    assert "model_version      = var.live_model_version" in main  # the live version and its bank threshold
    assert "threshold          = var.model_thresholds[tostring(var.live_model_version)].bank" in main
    assert 'name                 = "panic-bank-demo"' in ml and "for_each             = var.demo_endpoint" in ml
    policy = json.loads(text(ROOT / "infra" / "iam" / "lambda-predict-policy.json"))["Statement"]
    invoke = next(s for s in policy if s["Action"] == ["sagemaker:InvokeEndpoint"])
    assert invoke["Resource"] == f"arn:aws:sagemaker:us-east-1:{HOST}:endpoint/panic-bank-demo"  # that endpoint only
    assert '"panic-lambda-predict"      = { trust = "lambda-trust.json", policy = "lambda-predict-policy.json" }' in main
    outputs = text(DEV / "outputs.tf")
    assert 'output "prediction_url"' in outputs and 'output "prediction_route_arn"' in outputs
