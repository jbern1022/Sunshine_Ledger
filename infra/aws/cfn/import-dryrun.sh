#!/usr/bin/env bash
# Dry run of a CloudFormation IMPORT for one stack: creates the IMPORT change set, prints what
# CloudFormation would do, then deletes the change set and the empty REVIEW_IN_PROGRESS stack.
# It NEVER executes the change set, so no live resource is changed.
#
#   AWS_PROFILE=sunshine-ledger AWS_REGION=us-east-2 ./import-dryrun.sh <stack-name> <template.yaml> <import/NN-name.json>
#
# Lessons (stack 1, 2026-12-09): an import change set may not add Outputs, so they are stripped
# here (add them back with a normal update after the real import); every imported resource needs a
# DeletionPolicy (all templates now set Retain); ${ACCOUNT} and ${REGION} in the JSON are filled in.
# Stacks 2 and 4 use Fn::ImportValue on stack 1's exports, so stack 1 must be really imported and
# updated (to add its Outputs) before those can be dry-run. Stacks 3, 4 and 5 need `aws cloudformation
# package` first (local Lambda code).
set -euo pipefail
STACK=${1:?stack name}; TEMPLATE=${2:?template}; IDS=${3:?import json}
: "${AWS_PROFILE:?set AWS_PROFILE}"; : "${AWS_REGION:?set AWS_REGION}"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
echo "Account $ACCOUNT, region $AWS_REGION, stack $STACK"
if aws cloudformation describe-stacks --stack-name "$STACK" >/dev/null 2>&1; then
  echo "Stack $STACK already exists; refusing (a dry run needs a new name)." >&2; exit 1
fi
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
awk '/^Outputs:/{skip=1;next} /^[A-Za-z]/{skip=0} !skip' "$TEMPLATE" > "$TMP/t.yaml"
export ACCOUNT REGION="$AWS_REGION"
perl -pe 's/\$\{(\w+)\}/exists $ENV{$1} ? $ENV{$1} : $&/ge' "$IDS" > "$TMP/ids.json"
if grep -q '\${' "$TMP/ids.json"; then echo "Unfilled placeholder in $IDS (export the variable first):" >&2; grep -o '\${[A-Za-z_]*}' "$TMP/ids.json" | sort -u >&2; exit 1; fi
CS=import-dryrun-$(date +%Y%m%d%H%M%S)
cleanup() {
  aws cloudformation delete-change-set --stack-name "$STACK" --change-set-name "$CS" >/dev/null 2>&1 || true
  # Only ever delete the stack if it is still the empty review stub we created.
  st=$(aws cloudformation describe-stacks --stack-name "$STACK" --query 'Stacks[0].StackStatus' --output text 2>/dev/null || true)
  if [ "$st" = "REVIEW_IN_PROGRESS" ]; then aws cloudformation delete-stack --stack-name "$STACK"; echo "Cleaned up review stack."; fi
}
trap 'cleanup; rm -rf "$TMP"' EXIT
aws cloudformation create-change-set --stack-name "$STACK" --change-set-name "$CS" --change-set-type IMPORT \
  --resources-to-import "file://$TMP/ids.json" --template-body "file://$TMP/t.yaml" \
  --capabilities CAPABILITY_NAMED_IAM ${CFN_PARAMETERS:+--parameters "$CFN_PARAMETERS"} >/dev/null
for _ in $(seq 1 40); do
  st=$(aws cloudformation describe-change-set --stack-name "$STACK" --change-set-name "$CS" --query Status --output text)
  [ "$st" = CREATE_COMPLETE ] || [ "$st" = FAILED ] && break; sleep 3
done
aws cloudformation describe-change-set --stack-name "$STACK" --change-set-name "$CS" \
  --query '{Status:Status,Reason:StatusReason}' --output text
aws cloudformation describe-change-set --stack-name "$STACK" --change-set-name "$CS" \
  --query 'Changes[].ResourceChange.[Action,LogicalResourceId,ResourceType,Replacement]' --output text
echo "Dry run only: nothing was executed."
