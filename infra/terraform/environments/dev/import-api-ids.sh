#!/usr/bin/env bash
# One time, before the first terraform apply (CloudShell / Linux / macOS): write api-ids.auto.tfvars.json with the
# ids of the hand-built API's routes and integrations, so imports.tf adopts them. Commit the file it writes.
#   bash infra/terraform/environments/dev/import-api-ids.sh
set -euo pipefail
api=o4ej27ytq7
here="$(cd "$(dirname "$0")" && pwd)"
routes=$(aws apigatewayv2 get-routes --api-id "$api" --region us-east-1 --output json)
integrations=$(aws apigatewayv2 get-integrations --api-id "$api" --region us-east-1 --output json)
ROUTES="$routes" INTEGRATIONS="$integrations" python3 - "$here/api-ids.auto.tfvars.json" <<'PY'
import json, os, sys
routes = {r["RouteKey"]: r["RouteId"] for r in json.loads(os.environ["ROUTES"])["Items"]}
ints = {}
for i in json.loads(os.environ["INTEGRATIONS"])["Items"]:
    if i["IntegrationUri"].endswith(":function:panic-api"):
        ints["read"] = i["IntegrationId"]
    if i["IntegrationUri"].endswith(":function:panic-decide"):
        ints["decide"] = i["IntegrationId"]
assert len(routes) == 4 and len(ints) == 2, f"expected 4 routes and 2 integrations, found {routes} {ints}"
with open(sys.argv[1], "w") as f:
    json.dump({"api_route_ids": routes, "api_integration_ids": ints}, f, indent=2)
print(open(sys.argv[1]).read())
PY
