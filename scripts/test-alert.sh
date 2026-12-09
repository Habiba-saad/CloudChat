#!/usr/bin/env bash
set -euo pipefail
REGION="${AWS_REGION:-us-east-1}"; STACK="${STACK_NAME:-cloudchat}"
# Deliberate simulated alarm transition, not an actual production failure.
aws cloudwatch set-alarm-state --region "$REGION" --alarm-name "$STACK-lambda-errors" --state-value OK --state-reason "Preparing classroom alert demonstration"
aws cloudwatch set-alarm-state --region "$REGION" --alarm-name "$STACK-lambda-errors" --state-value ALARM --state-reason "Simulated test alarm for SET 472 demonstration"
echo "Check confirmed SNS subscriber inbox and CloudWatch alarm history."
