# CloudChat: A Secure Serverless Real-Time Group Chat Application on AWS
**SET 472 — Cloud Computing · Project 9**

**Instructor:** Dr. Cherry Aly  
**Institution:** Egyptian Chinese University  
**Team:** [team number]  
**Members / IDs:** [fill in]  
**Public URL:** [insert actual deployed URL]  
**Git repository:** [insert actual repository]

> Draft only. Implementation design and source code exist; replace all evidence placeholders with results from the deployed stack. Format into the required 8–12 pages and verify with the latest evaluation form.

## 1. Problem statement and target users
Student project teams need immediate, persistent communication across devices. CloudChat provides a shared group space for text messages, small files and read receipts without running a permanently provisioned application server. The target users are small student teams, clubs and project groups.

## 2. Project objectives and scope
The application implements verified account registration, sign-in, invitation-based groups, persistent text messages, file attachments and read receipts. The architecture is designed to demonstrate public cloud deployment, integration of managed services, security, elastic scale, observability and automated provisioning. Voice/video calls, enterprise administration and end-to-end encryption are outside the coursework scope.

## 3. Architecture and networking
[Insert architecture diagram from README and label the HTTPS/WSS boundaries.]
A browser serves as the client. CloudFront serves static files from a private S3 origin. Cognito authenticates users, while HTTP API Gateway validates access tokens. A WebSocket API authorizer consumes a one-time credential issued by the HTTP backend. AWS Lambda performs business logic and DynamoDB stores groups, membership, messages and active connections. The separate S3 attachment bucket accepts short-lived signed uploads and downloads authorized for group members. CloudWatch collects metrics and an SNS topic sends alert notifications.

## 4. Service and deployment models
The deployment model is public cloud: resources are owned and hosted by AWS. The application uses Function as a Service (Lambda) and managed platform capabilities (API Gateway, Cognito and DynamoDB), as well as object storage and CDN. Managed services reduce server provisioning and patching overhead. On-demand billing aligns resource utilization with traffic.

## 5. Security design
Cognito verifies email accounts and issues access JWTs; the HTTP authorizer validates the issuer and client audience. WebSocket authentication uses a single-use ticket with a 60-second maximum redemption window and server-side connection identity. Each action validates group membership. User-supplied text is rendered as text rather than HTML. TLS protects browser and service communications; S3 uses AES-256 at rest and DynamoDB has default encryption. IAM execution policies are scoped to specific resources and API connections, and the ticket authorizer is further restricted to ticket partition keys. File URLs expire within five minutes and the bucket is private. No AWS keys are embedded in Git.
[Insert Cognito, S3 encryption, IAM roles and negative authorization test evidence.]

## 6. Scalability and evaluation
API Gateway and Lambda are managed, elastic services; DynamoDB runs in on-demand capacity mode. A secondary index eliminates full-table scanning for user-associated records. Group fanout is synchronous and intended for modest group sizes; greater scale would require batched/asynchronous delivery. The load-test script validates real message delivery under 10, 25 and 50 concurrent sessions.

| Concurrent sessions | Connected | Received/expected | p95 latency (ms) | Errors |
|---:|---:|---:|---:|---:|
| 10 | [measure] | [measure] | [measure] | [measure] |
| 25 | [measure] | [measure] | [measure] | [measure] |
| 50 | [measure] | [measure] | [measure] | [measure] |

Method: one dedicated verified account, independent concurrent WebSocket connections, five parallel sends per run, actual elapsed time from send to receive. This does not simulate distinct users. [Insert load-test graph, real CloudWatch concurrent execution and metric screenshots. Discuss actual results, limitations and observed bottlenecks.]

## 7. Monitoring
CloudWatch dashboard tracks Lambda invocation count, error count, p95 function duration, concurrent executions, API Gateway connections and API Gateway messages. An alarm is configured to send SNS email notifications when application Lambda errors reach at least one in a minute. A deliberately simulated CloudWatch alarm state transition tests the notification path.
[Insert actual dashboard, alarm history and email screenshot; specify whether the alarm was simulated.]

## 8. Infrastructure as Code and deployment
CloudFormation defines S3, CloudFront, Cognito, DynamoDB, API Gateway endpoints, Lambda, least-privilege execution roles, monitoring and SNS. The deployment script packages source code, applies the template and publishes frontend assets with generated public service identifiers. It can redeploy without manually configuring all services.
[Insert successful stack status, public URL and example deployment output.]

## 9. Cost analysis
Use the workload assumptions in COST_WORKSHEET.md, generate an estimate with the AWS Pricing Calculator and discuss the real result. Distinguish list price from free tier or credit coverage. A billing alert is required before launching the stack. Cost reductions include short-lived logs and files, a narrow student demo workload, no always-running virtual machines, a request-based data model, and deletion after grading.
[Insert provider cost estimate link/export and monthly amount.]

## 10. Challenges and lessons learned
[Replace with real challenges encountered, e.g. IAM permission restrictions, verification, WebSocket authorization, deployment timing, index eventual consistency, cost monitoring. Explain how the team solved them.]

## 11. Contributions
| Member name / ID | Actual implementation and testing contribution |
|---|---|
| [member 1] | [fill in] |
| [member 2] | [fill in] |
| [member 3] | [fill in] |
| [member 4] | [fill in] |
| [member 5] | [fill in] |

## 12. Conclusion
CloudChat illustrates how serverless computation, managed NoSQL persistence and bidirectional messaging can support a real-time group chat application. Complete the conclusion using measured results of the cloud deployment, load test, and monitoring alert instead of claiming unverified operation.

## References
AWS official documentation links in README.md; add access dates and the AWS Pricing Calculator export.

## Demo plan (10 minutes)
1. 0:00–1:30 — Problem, architecture and AWS services.
2. 1:30–4:00 — Login with two users, create/join group, send message, read receipt, file sharing and history.
3. 4:00–5:30 — Security: Cognito, private bucket, membership checks and IAM.
4. 5:30–7:30 — Load-test results and CloudWatch/SNS evidence.
5. 7:30–9:00 — CloudFormation template and stack, public URL and cost.
6. 9:00–10:00 — Contributions and conclusion. Every member should answer a question.
