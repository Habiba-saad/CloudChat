# AWS monthly estimate worksheet (to complete in AWS Pricing Calculator)

Region: US East (N. Virginia) — us-east-1. Illustrative workload, NOT a provider quotation or actual usage. Use https://calculator.aws/ to generate the real monthly estimate required by the rubric.
 
- 20 monthly active users; 1,000 new text chat messages per month.
- 5 average online recipient sessions per message, including sender: 1,000 incoming + 5,000 outgoing WebSocket messages. Add 6,000 read event messages as allowance; total 12,000 WebSocket messages.
- 20 users × 10 sessions × 30 minutes = 6,000 connection minutes.
- 2,000 HTTP API requests.
- 6,000 Lambda invocations, 256 MB memory, 500 ms mean assumed duration (750 GB-seconds).
- DynamoDB on-demand: 10,000 writes and 30,000 reads (estimate; each group fanout queries memberships and connections), average stored data 100 MB.
- S3: 1 GB stored, 300 PUT/POST requests, 2,000 GET requests.
- CloudFront: 1 GB data transfer, 5,000 HTTPS requests; S3 attachment downloads are billed separately.
- Cognito: 20 monthly active users, Lite plan.
- CloudWatch: one dashboard, one standard-resolution alarm, 100 MB log ingestion and short retention.
- SNS: 10 email notifications.

In AWS Pricing Calculator select the corresponding services and enter these illustrative usage numbers; inspect current pricing and free tier eligibility before deployment. Include one-time and monthly costs, region, assumptions and exported estimate link/PDF. If an individual service is not available in the public calculator, use that service's official pricing page and record the calculation in the report. Costs before credits are not the same as out-of-pocket costs after credits. Student credits may cover the small test workload; never claim AWS is universally free. 
