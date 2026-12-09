# CloudChat — SET 472 · Real-Time Chat Application

Serverless AWS coursework project. CloudChat supports verified user accounts, private invite-based group chats, instant WebSocket messages, stored chat history, secure file sharing (1 byte–10 MB) and group read receipts.

**Status:** Source code and Infrastructure as Code prepared; seven offline contract tests pass. AWS deployment, browser end-to-end testing, live load tests, alarm confirmation, cost calculator export and evidence screenshots are still required. No AWS account credentials are included. Do not claim those checks have passed until you actually run them.

## Quick start (AWS CloudShell — no local tools required for deployment)

1. Sign in to the team's AWS account at https://console.aws.amazon.com/. Select **US East (N. Virginia), us-east-1**. Check Billing and Cost Management for the account plan, remaining credits and service availability first. Use only free-tier/approved credits.
2. Create a small **AWS Budgets budget / billing alert** on day one: Billing and Cost Management → Budgets → Create budget → use the zero-spend or monthly cost budget template (e.g. USD 1); enter the team email. This alert is separate from the technical CloudWatch alarm. An alert is NOT a hard spending cap. Do not upgrade an account or enable paid-only services without the team's approval.
3. Open the CloudShell icon in the AWS Console (same region). In CloudShell, choose **Actions → Upload file** and upload the ZIP supplied with this project. CloudShell includes AWS CLI; do not paste access keys or passwords into chat, Git or the shell.
4. Run the following commands (replace the example email with your own address):

   ```bash
   unzip -o CloudChat_AWS_Project.zip
   cd CloudChat
   bash scripts/deploy.sh your-email@example.com
   ```

   The script uses the current AWS sign-in, creates a private code-artifact bucket, deploys the CloudFormation stack and publishes the static frontend. CloudFront can take several minutes to finish. The final **OPEN:** link is your real public HTTPS URL. Save it for the evaluation form. The deployment script must have permission to manage the resources in the template (including IAM roles). AWS Academy lab accounts may restrict these resources; check availability and ask your instructor if a service is blocked rather than switching to a paid account.

5. AWS SNS sends a subscription confirmation to the email entered in the command. Open the email and confirm it. Otherwise the technical alarm will not deliver email.
6. Open the website URL. Register two separate verified test accounts; Cognito emails each a verification code. Verify both, sign in as Alice and Bob in different browser profiles or devices, set display names and create a group. Copy its invite code from Alice's group and join as Bob. Send a text message, verify it arrives without refreshing, open the chat to observe the read receipt, share a small PDF/image and download it. Refresh and check message history.

If deployment fails, use CloudFormation → Stacks → cloudchat → Events, and find the earliest CREATE_FAILED reason. Do not run the deploy command repeatedly if the stack is in ROLLBACK_COMPLETE; inspect and delete the failed stack first (after verifying it contains no important data). A permission error may mean the AWS account/plan does not allow the resource. The code has not been cloud-deployed in this workspace.

### Local source inspection

Open `frontend/index.html` for the static authentication UI (the default config has no cloud endpoints). Do not expect real sign-in or chat until the deployment script generates and uploads config.js. The interface uses plain HTML/CSS/JS to avoid npm build/dependency installation; backend Python 3.12 uses the Lambda runtime's AWS SDK.

### Offline tests

Run from the CloudChat directory:

```bash
python3 tests/test_backend.py
node --check frontend/app.js
node --check scripts/load-test.mjs
bash -n scripts/deploy.sh scripts/cleanup.sh scripts/test-alert.sh
```

Tests exercise the Lambda logic with in-memory AWS test doubles, not a real DynamoDB, API Gateway or signed S3 transfer. They prove application contract behavior, not AWS deployment success.

## Architecture

```mermaid
flowchart TD
  UI[Browser] -->|HTTPS| CDN[CloudFront]
  CDN --> WEB[(Private S3 website)]
  UI -->|Sign-up and sign-in| COG[Cognito]
  UI -->|HTTPS access JWT| HTTP[HTTP API Gateway]
  UI <-->|WSS one-time ticket| WS[WebSocket API Gateway]
  HTTP --> APP[Application Lambda]
  WS --> AUTH[Ticket Authorizer Lambda]
  AUTH --> DB[(DynamoDB)]
  WS <--> APP
  APP <--> DB
  APP --> FILES[(Private S3 files)]
  UI <-->|Time-limited upload/download| FILES
  APP --> CW[CloudWatch metrics and logs]
  WS --> CW
  CW --> SNS[SNS email alert]
```

Public-cloud deployment. FaaS (Lambda), PaaS/managed services (DynamoDB, API Gateway, Cognito), object storage, CDN and monitoring. No EC2/always-running server, database server administration or NAT Gateway.

## Cloud service responsibilities

| AWS service | Responsibility |
|---|---|
| CloudFront | Public HTTPS URL, private S3 origin authenticated by OAC |
| S3 | Static web files, separate encrypted private attachments bucket |
| Cognito User Pool | Sign-up, email verification, password reset, token-based authentication |
| API Gateway HTTP API | JWT-authenticated group operations, history, attachment links and socket tickets |
| API Gateway WebSocket API | Persistent bidirectional transport, routes connect/disconnect/send/read |
| Lambda | Application functions and separate ticket authorizer |
| DynamoDB | On-demand NoSQL persistence; TTL for ephemeral connection/ticket items |
| IAM | Resource-scoped execution roles; only ticket delete access for authorizer |
| CloudWatch | Logs (7-day retention), metrics dashboard, alarm on application Lambda errors |
| SNS | Technical alert email |
| CloudFormation | Repeatable infrastructure definition in infra/template.json |

### Message sequence

1. User signs in, receives verified Cognito access JWT.
2. Browser requests a short-lived single-use ticket over authenticated HTTPS.
3. WebSocket authorizer atomically consumes the ticket in DynamoDB; connect route records the connection with user identity and expiry. Tokens are never put in the WebSocket URL.
4. Browser sends JSON `{"action":"send","groupId":"...","text":"Hello"}`.
5. App Lambda looks up the authenticated connection, checks group membership and stores the message with server timestamp and server-generated ID.
6. Lambda queries group membership and currently connected user sessions through the secondary index and posts to each recipient using API Gateway Management API.
7. Opening a conversation marks the latest seen message. The stored per-member last-read message advances only forwards; the event reaches other group members. Sender displays names of readers. Chat history reconciles missed messages on reconnect.

### NoSQL design (single table)

| Partition key (pk) | Sort key (sk) | Contents |
|---|---|---|
| USER#uid | META | display name |
| GROUP#gid | META | name, owner, server timestamp |
| GROUP#gid | MEMBER#uid | membership, lastRead, GSI user/group lookup |
| GROUP#gid | MSG#timestamp#uuid | sender, text, optional file record |
| GROUP#gid | FILE#fid | file object key, owner, expected size |
| CONN#connectionId | META | user, expiry, GSI user/connection lookup |
| TICKET#random | META | one-time ticket, user, TTL, session expiry |

The ByUser index supports querying groups and connections without scanning the whole table. IAM permits only this table/index. DynamoDB encrypts stored data by default using AWS-owned keys. Lambda never accepts client-supplied sender identity. Read/write APIs and download URL issuance check membership. File bucket blocks public access, enforces TLS and AES-256 server-side encryption. Signed POST enforces exact file size, attached files are served as download, and URLs expire after five minutes. Files expire after 30 days for this coursework environment. The app retrieves the latest 100 messages; older messages remain stored but pagination is not implemented. Group access is by possession of a random invite code; share it privately. No end-to-end encryption or malicious-file scanning is claimed. The demo supports modest groups, not an unlimited enterprise fan-out service.

## Load test (required for scalability evidence)

After a successful AWS deployment and confirmed student credits, create one dedicated verified test account in the web app. In CloudShell from the project directory, use Node.js 22+ (check `node -v`; if unavailable run on a laptop with Node 22+ and copy the deployment-outputs.json file).

```bash
read -r -s -p "Test account password: " CHAT_TEST_PASSWORD; echo
export CHAT_TEST_PASSWORD
node scripts/load-test.mjs your-test-email@example.com 10
node scripts/load-test.mjs your-test-email@example.com 25
node scripts/load-test.mjs your-test-email@example.com 50
unset CHAT_TEST_PASSWORD
```

This script runs 10, 25, then 50 concurrent authenticated WebSocket **sessions** under one test identity (not 50 distinct people). For each stage, five parallel message sends are broadcast to every connected session; expected deliveries, received deliveries, p50/p95 latency, maximum latency and error count are measured from observed events. It creates a new isolated load-test group for each run. Results are saved as load-results-*.json; copy those to your report. Do not use invented results. First run 10 sessions; stop if costs, errors or quotas are unexpected.

Open CloudWatch → Dashboards → cloudchat-monitoring. Select the load-test time window. Capture Lambda invocations, concurrent executions, duration, errors and API Gateway connection/message metrics. If metrics appear empty initially, wait several minutes for aggregation and select the correct region/stage.

## Monitoring and alert test

The stack creates a CloudWatch alarm on the application Lambda Errors metric (at least one error/minute). SNS delivers the alarm once the email subscriber confirms. To demonstrate alarm delivery deliberately without creating a dangerous failing endpoint:

```bash
bash scripts/test-alert.sh
```

This is explicitly a **simulated alarm transition**; CloudWatch may quickly restore the real metric state. Capture Alarm History and the delivered SNS email. Don't describe the alert trigger as an actual failure. The dashboard captures real metrics from normal traffic/load testing.

## Report/cost estimate and Git

Use docs/REPORT_DRAFT.md as an English report starting point, not final verified evidence. Fill in your name/IDs, public URL, actual load-test screenshot, actual security and monitoring screenshots, cost calculator export, contribution log and challenges. Cost worksheet: docs/COST_WORKSHEET.md. Create an original GitHub repository (private initially if preferred). Upload this source folder, README, infra, tests and docs. Do not publish passwords, JWT tokens, access keys, actual customer data or signed upload/download URLs. The config fields generated at deployment are public identifiers, not AWS secrets.

## Useful AWS official documentation

- Free Tier: https://aws.amazon.com/free/
- Pricing Calculator: https://calculator.aws/
- HTTP API JWT authorization: https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html
- WebSocket Lambda authorizers: https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-websocket-api-lambda-auth.html
- Private S3/CloudFront OAC: https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-restricting-access-to-s3.html
- Presigned uploads: https://docs.aws.amazon.com/AmazonS3/latest/userguide/PresignedUrlUploadObject.html

## Clean up after grading

The instructor requires removing unused resources. Do this **only after grading** and after saving report evidence. Deletes all messages, accounts and files belonging to the stack:

```bash
bash scripts/cleanup.sh
```

Confirm by typing DELETE-cloudchat. Review Billing for remaining resources and remove the separate budget only if no longer needed. A failed/rolled-back deployment may need manual cleanup. No destructive cleanup is performed by the deployment script.
