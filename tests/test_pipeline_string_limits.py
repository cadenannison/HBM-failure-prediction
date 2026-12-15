"""SageMaker rejects a pipeline definition whose ContainerEntrypoint/ContainerArguments strings exceed 256 characters.

It only checks at UpdatePipeline time (a Terraform apply), so catch it here instead.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_CONTAINER_STRING = 256


def test_committed_pipeline_container_strings_fit_sagemaker_limit():
    definition = json.loads((ROOT / "ml" / "pipeline.json").read_text())
    too_long = []
    for step in definition["Steps"]:
        spec = step.get("Arguments", {}).get("AppSpecification", {})
        for field in ("ContainerEntrypoint", "ContainerArguments"):
            for value in spec.get(field, []):
                if isinstance(value, str) and len(value) > MAX_CONTAINER_STRING:
                    too_long.append((step["Name"], field, len(value)))
    assert not too_long, f"over {MAX_CONTAINER_STRING} characters: {too_long}"
