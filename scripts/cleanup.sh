#!/usr/bin/env bash
set -euo pipefail
REGION="${AWS_REGION:-us-east-1}"; STACK="${STACK_NAME:-cloudchat}"
export AWS_PAGER=""
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
ARTIFACTS="$STACK-code-$ACCOUNT-$REGION"
echo "WARNING: deletes all CloudChat data, messages, files, accounts and website in $STACK ($REGION)."
read -r -p "Type DELETE-$STACK to proceed: " answer
[[ "$answer" == "DELETE-$STACK" ]] || exit 1
for key in WebBucket FilesBucket; do
  B=$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" --query "Stacks[0].Outputs[?OutputKey=='$key'].OutputValue | [0]" --output text)
  if [[ "$B" != "None" && -n "$B" ]]; then aws s3 rm "s3://$B" --recursive --region "$REGION"; fi
done
aws cloudformation delete-stack --stack-name "$STACK" --region "$REGION"
aws cloudformation wait stack-delete-complete --stack-name "$STACK" --region "$REGION"
aws s3 rb "s3://$ARTIFACTS" --force --region "$REGION"
echo "Deleted application stack; delete the separate billing budget if no longer needed."
