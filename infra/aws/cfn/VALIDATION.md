# Template validation record (2026-12-01)

Tools: cfn-lint 1.61.0, cfn-guard 3.4.0 with the AWS guard-rules-registry 1.0.2 `wa-Security-Pillar` rule set,
and `aws cloudformation validate-template` (syntax only). Run again after any edit:

```bash
cfn-lint --ignore-checks W3002 infra/aws/cfn/0*.yaml
cfn-guard validate --rules wa-Security-Pillar.guard --data infra/aws/cfn/<file> --output-format json
```

## cfn-lint

Two real errors found and fixed (`validate-template` had passed both):

* `02-security-audit.yaml`: `!GetAtt AuditTrail.TrailArn` is not an attribute; it is `Arn`.
* `03-monitoring.yaml`: `Disabled` is not a property of `HealthCheckConfig`.

Remaining: W3002 on three Lambda `Code:` paths (03, 04, 05). Expected: they are local directories that
`aws cloudformation package` replaces with an S3 location (see README). No other findings.

## cfn-guard (wa-Security-Pillar): triage

`06-cost-guardrails.yaml` is clean. Everything below is a deliberate choice or a rule limitation, not an
unnoticed gap. The live account matches the templates on each point.

| Rule | Where | Verdict | Reason |
|---|---|---|---|
| `S3_BUCKET_SSL_REQUESTS_ONLY` | 01, 05 (all buckets) | **False positive** | The rule only accepts a statement with `Resource: "*"` and a boolean `false`. Ours deny `s3:*` on the bucket and its objects when `aws:SecureTransport` is `"false"`, the standard IAM form, and are identical on the live buckets. The CloudTrail bucket's Allow statements are also listed by this rule; they are not meant to match. |
| `IAM_NO_INLINE_POLICY_CHECK` | 02, 03, 04, 05 | **Accepted** | Each role or user has one policy written for that one job and scoped to specific resources. Customer-managed policies would add objects without adding safety. |
| `LAMBDA_INSIDE_VPC` | 03, 04, 05 | **Accepted** | The functions only call AWS APIs. A VPC would need NAT or endpoints, which costs money against the $100 gate and adds a way for them to break during an outage. |
| `S3_BUCKET_LOGGING_ENABLED` | 01 (3 buckets), 05 | **Open, optional** | Server access logs need a log bucket and add cost. Writes to the evidence vault are already logged as CloudTrail data events. Revisit if a funder asks for read access logs. |
| `CLOUDTRAIL_S3_DATAEVENTS_ENABLED` | 02 | **Accepted** | Data events are on for evidence-vault writes only, on purpose, to keep data-event charges near zero. |
| `CLOUD_TRAIL_CLOUD_WATCH_LOGS_ENABLED` | 02 | **Open, optional** | Needs a log group and role, and ingestion cost. Not needed for the evidence claims; the trail is already validated and kept 365 days. |
| `CLOUD_TRAIL_ENCRYPTION_ENABLED` | 02 | **Open, decision for Joe** | Trail logs use SSE-S3, not a KMS key. A customer key costs about $1 a month plus requests (unverified) and needs a key policy for CloudTrail. Worth doing only if a funder asks. |
