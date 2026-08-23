#!/usr/bin/env bash
# Apply AEH IntegrationTestScenario resources to the Konflux cluster.
#
# Usage:
#   ./scripts/apply-aeh-its.sh                 # apply all
#   ./scripts/apply-aeh-its.sh --dry-run       # preview only
#   ./scripts/apply-aeh-its.sh --delete        # remove all AEH ITS resources
#
# Prerequisites:
#   - oc/kubectl logged in to the Konflux cluster
#   - Target namespace: ai5-marketplace-tenant
#   - RBAC for pod creation must already exist on the external workload cluster
#   - integration-test-kubeconfig Secret must exist in ai5-marketplace-tenant

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ITS_DIR="$REPO_ROOT/.tekton/aeh-integration-tests"
NAMESPACE="ai5-marketplace-tenant"

ACTION="apply"
DRY_RUN=""

for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN="--dry-run=client"; echo "=== DRY RUN MODE ===" ;;
    --delete)  ACTION="delete" ;;
  esac
done

if [ "$ACTION" = "delete" ]; then
  echo "=== Deleting AEH IntegrationTestScenarios ==="
  for f in "$ITS_DIR"/*.yaml; do
    echo "  Deleting: $(basename "$f")"
    oc delete -f "$f" --ignore-not-found=true -n "$NAMESPACE" || true
  done
  echo "Done."
  exit 0
fi

echo "=== Applying AEH IntegrationTestScenarios ==="
for f in "$ITS_DIR"/*.yaml; do
  echo "  Applying: $(basename "$f")"
  oc apply -f "$f" -n "$NAMESPACE" $DRY_RUN
done

echo ""
echo "=== Applied $(ls "$ITS_DIR"/*.yaml | wc -l | tr -d ' ') IntegrationTestScenarios ==="
echo "Namespace: $NAMESPACE"
echo ""
echo "Verify with:"
echo "  oc get integrationtestscenarios -n $NAMESPACE -l abevalflow/engine=aeh"
