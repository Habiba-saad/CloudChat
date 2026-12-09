#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
REGION="${AWS_REGION:-us-east-1}"
STACK="${STACK_NAME:-cloudchat}"
EMAIL="${1:-}"
if [[ -z "$EMAIL" ]]; then echo "Usage: bash scripts/deploy.sh your-email@example.com"; exit 1; fi
if [[ ! "$STACK" =~ ^[a-z][a-z0-9-]{0,30}$ ]]; then echo "STACK_NAME: lowercase letters, digits, and hyphens, starting with a letter"; exit 1; fi
export AWS_PAGER=""
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
ARTIFACTS="$STACK-code-$ACCOUNT-$REGION"
echo "Deploying to $REGION, account $ACCOUNT. Ensure a budget alert is already configured."
if ! aws s3api head-bucket --bucket "$ARTIFACTS" --region "$REGION" 2>/dev/null; then
  if [[ "$REGION" == "us-east-1" ]]; then aws s3api create-bucket --bucket "$ARTIFACTS" --region "$REGION"; else aws s3api create-bucket --bucket "$ARTIFACTS" --region "$REGION" --create-bucket-configuration LocationConstraint="$REGION"; fi
fi
aws s3api put-public-access-block --bucket "$ARTIFACTS" --region "$REGION" --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-encryption --bucket "$ARTIFACTS" --region "$REGION" --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
(cd backend && zip -q "$TMP/backend.zip" app.py authorizer.py)
HASH=$(sha256sum "$TMP/backend.zip" | cut -d' ' -f1)
aws s3 cp "$TMP/backend.zip" "s3://$ARTIFACTS/$HASH.zip" --region "$REGION"
aws cloudformation deploy --stack-name "$STACK" --template-file infra/template.json --region "$REGION" --s3-bucket "$ARTIFACTS" --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND --parameter-overrides CodeBucket="$ARTIFACTS" CodeKey="$HASH.zip" AlertEmail="$EMAIL" --no-fail-on-empty-changeset
aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" --query 'Stacks[0].Outputs' --output json > "$TMP/outputs.json"
python3 - "$TMP/outputs.json" "$TMP" <<'PY'
import json,sys,pathlib
outputs={d["OutputKey"]:d["OutputValue"] for d in json.load(open(sys.argv[1]))}
cfg={k:outputs[v] for k,v in {"region":"Region","clientId":"CognitoClientId","httpUrl":"HttpUrl","socketUrl":"SocketUrl"}.items()}
p=pathlib.Path(sys.argv[2])
(p/"config.js").write_text("window.CLOUDCHAT_CONFIG = "+json.dumps(cfg)+";\n")
(p/"outputs.env").write_text("\n".join(f"{k}={v}" for k,v in outputs.items())+"\n")
print("Public website:",outputs["WebUrl"])
PY
source "$TMP/outputs.env"
for file in index.html styles.css app.js; do aws s3 cp "frontend/$file" "s3://$WebBucket/$file" --region "$REGION"; done
aws s3 cp "$TMP/config.js" "s3://$WebBucket/config.js" --region "$REGION" --content-type application/javascript
aws cloudfront create-invalidation --distribution-id "$DistributionId" --paths '/*' >/dev/null
cp "$TMP/outputs.json" deployment-outputs.json
echo "OPEN: $WebUrl"
echo "Confirm SNS subscription in $EMAIL. Monitor dashboard $DashboardName."
