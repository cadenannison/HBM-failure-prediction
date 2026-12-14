# PANIC Makefile: the class's local-validate target (Labs 1 and 2), for macOS and Linux.
# Windows: powershell -ExecutionPolicy Bypass -File scripts\validate-local.ps1 (same checks).
#   make local-validate   apply storage + IAM to LocalStack, check them, save docs/evidence/final-localstack-output.txt
#   make local-clean      stop LocalStack and forget the local state
#   make check            lint, every test, coordination checks (scripts/check.py)

LOCAL_ENV = infra/terraform/environments/local
LOCAL_OUT = docs/evidence/final-localstack-output.txt
LOCAL_AWS = AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test AWS_PROFILE= aws --endpoint-url http://localhost:4566 --region us-east-1

.PHONY: local-validate local-clean check

local-validate:
	@docker compose up -d --wait
	@mkdir -p docs/evidence
	@rm -f $(LOCAL_ENV)/terraform.tfstate $(LOCAL_ENV)/terraform.tfstate.backup
	@set -e; { \
	  echo "PANIC - LocalStack validation, $$(date -u '+%Y-%m-%d %H:%M') UTC"; \
	  echo "== terraform init"; terraform -chdir=$(LOCAL_ENV) init -input=false -no-color; \
	  echo "== terraform apply"; terraform -chdir=$(LOCAL_ENV) apply -auto-approve -input=false -no-color; \
	  BUCKET=$$(terraform -chdir=$(LOCAL_ENV) output -raw bucket); \
	  TABLE=$$(terraform -chdir=$(LOCAL_ENV) output -raw audit_table); \
	  echo "== sts get-caller-identity (expected account 000000000000)"; $(LOCAL_AWS) sts get-caller-identity; \
	  echo "== $$BUCKET versioning, public access block, encryption"; \
	  $(LOCAL_AWS) s3api get-bucket-versioning --bucket $$BUCKET; \
	  $(LOCAL_AWS) s3api get-public-access-block --bucket $$BUCKET; \
	  $(LOCAL_AWS) s3api get-bucket-encryption --bucket $$BUCKET; \
	  echo "== DynamoDB $$TABLE"; $(LOCAL_AWS) dynamodb describe-table --table-name $$TABLE --query 'Table.[TableStatus,GlobalSecondaryIndexes[].IndexName]'; \
	  echo "== IAM roles (panic-*)"; $(LOCAL_AWS) iam list-roles --query 'Roles[?starts_with(RoleName, `panic`)].RoleName'; \
	  echo "PASS: LocalStack validation complete"; \
	} 2>&1 | tee $(LOCAL_OUT)
	@$(MAKE) --no-print-directory local-clean

local-clean:
	@docker compose down
	@rm -f $(LOCAL_ENV)/terraform.tfstate $(LOCAL_ENV)/terraform.tfstate.backup

check:
	python scripts/check.py
