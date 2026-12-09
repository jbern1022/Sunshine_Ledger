# Who maintains Sunshine Ledger and what it costs (operating evidence, 2026-12-09)

Draft for the grant dossier. Todoist 6j5JXcqpH9pxfMGp (narrow slice of 6hWgXrm7vcjhG4Gp).

## Named owners

Sunshine Ledger is currently run by one person. Every role below is Joe Bernal (Bernal Field Works). This is stated plainly, not hidden: it is the single-founder dependence risk the project tracks (red-team risk #10).

| Function | Owner | Backstop / evidence |
|---|---|---|
| Ingestion (nightly) | Joe Bernal | Nightly run log; change detection; public status page |
| Corrections | Joe Bernal | Public corrections log https://sunshineledger.josephbernal.com/corrections (RSS: /corrections/feed.xml; each bill page lists its own); process in /methodology#corrections |
| Incidents | Joe Bernal | docs/RUNBOOK.md incident log; uptime alarm emails to the admin mailbox |
| Backups | Joe Bernal | Nightly dump to S3 (versioned, 30-day expiry); weekly standby refresh restores the latest dump and checks entity/claim counts |
| AWS account and spend | Joe Bernal | Budget alerts; Cost Anomaly Detection; CloudTrail (multi-region, log validation) |

Mitigations for the single owner: the AWS side is captured as six CloudFormation stacks (infra/aws/cfn, validated in a separate test account), the RUNBOOK documents manual start/stop and failback, and an automatic pilot-light standby keeps the site readable if the home connection drops.

## Actual billed AWS cost (Cost Explorer, Sunshine_Ledger account, before credits)

Source: Cost Explorer, UnblendedCost, credits and refunds excluded, pulled 2026-12-09. These are actual billed amounts, not estimates. Cost Explorer can lag a day or two.

| Month | Gross | Credits applied | Net charged |
|---|---|---|---|
| 2026-11 | $1.43 | -$1.43 | $0.00 |
| 2026-12 (through ~12-09, partial) | $2.33 | -$2.33 | $0.00 |

By service, gross:

| Service | Nov | Dec (partial) |
|---|---|---|
| Route 53 (health check) | $0.59 | $1.38 |
| EC2 - Other (EBS volume, IP) | $0.37 | $0.62 |
| EC2 - Compute (standby runtime) | $0.20 | $0.00 |
| KMS (evidence signing key) | $0.13 | $0.26 |
| S3 | $0.03 | $0.06 |
| Cost Explorer API | $0.08 | - |
| VPC | $0.03 | - |
| CloudWatch | - | $0.01 |

Notes for readers:
- Paid plan with $131.81 of credits remaining on 2026-12-09. The credits, not Sunshine's own funds, covered all charges so far.
- The budget is $200/month with alerts at 75/100/125% and a forecast alert, and a budget action that stops the standby instance if breached. Spend to date is under 2% of it.
- These figures are by service, not by tag. Cost-allocation-tag reporting is not available to this account (denied by the managed account policy), so a per-component breakdown by tag cannot be produced.
- Cost is low partly because the standby instance is stopped except during its weekly refresh and any failover. December compute is near $0 so far.
- Not yet included: a full 30-day window with the whole stack running. That is the $100 gate (window 12-15 to 01-14). This document is interim.
- GuardDuty could not be enabled on this account (explicit deny in the managed policy), so no GuardDuty cost is projected.

## Status page as the incident and freshness record

Public status page: https://d21z9fmiu2i8g3.cloudfront.net/ (a Lambda refreshes it every 15 minutes). Independent uptime evidence comes from a Route 53 health check on the API, not from the home server.
