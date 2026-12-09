# Template validation record (2026-12-01)

Tools: cfn-lint 1.61.0, cfn-guard 3.4.0 with the AWS guard-rules-registry 1.0.2 `wa-Security-Pillar` rule set,
and `aws cloudformation validate-template` (syntax only). Run again after any edit:

```bash
cfn-lint infra/aws/cfn/0*.yaml --ignore-checks W3002 < /dev/null   # files FIRST: --ignore-checks takes a list and would swallow a filename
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

## Test deploy in the Lab project (2026-12-01)

All six stacks were built from nothing in account 161160658418 (Bernal_FieldWorks_Lab) with
`aws cloudformation package` + `deploy`, in the order of the README, then updated once to test the update path.
Pre-deployment validation passed on every create and update. Nothing was changed in the Sunshine account.

Worked, as tested:

* Object Lock on the evidence vault reads back GOVERNANCE, 365 days, versioned, account-regional name.
* Uptime bridge Lambda reads the Route 53 check (16 of 16 checkers) and publishes the metric.
* Forcing the `sunshine-ledger-api-down` alarm reached the control Lambda through SNS (3 invocations, 0 errors). It
  correctly refused to start the standby because the health check showed the origin healthy.
* Control Lambda `{"action":"refresh"}` retagged and started the standby in about 20 seconds (tag-scoped permissions work).
* Status publisher wrote `status.json` and `index.html`; CloudFront (OAC) served both with HTTP 200.
* Budget, budget stop action, anomaly monitor and subscription created; their notification settings match the live account.

Settings parity: 64 settings files from the live account were compared with the Lab copy after normalising account
and resource ids; 53 were identical. The 11 differences:

| Difference | Verdict |
|---|---|
| Live `sunshine-ledger-uptime-bridge-role` log permission is `arn:aws:logs:us-east-2:269314582841og-group:...` (the `:l` was eaten by zsh) | **Live defect.** The bridge cannot write logs; its log group holds 0 bytes. Template is correct. Fix the live policy. |
| Live alarm description still names the deleted health check `e9a215ae-...` | Live is stale; the template names the current check. |
| Weekly-refresh schedule had no description in the template | Fixed. |
| Live had no explicit log groups; Lambda created them | Templates now define the three log groups with the live retention (14, 30, 14 days) because the roles cannot create a group. |
| EC2 tags, schedule timestamps, SNS policy Sid, SNS subscription counts, CloudFront caller reference, an `AWS Health` rule description suffix, an empty vs missing lifecycle prefix, the Cognito pool placeholder I passed | Cosmetic or test artefacts. |

Unresolved: in the Lab account the three Lambdas ran but no log streams reached their log groups, although the groups,
retention, role policy and a policy simulation are all correct. Cause not found; the live status and control Lambdas do log.

## Import dry run, stack 1 (2026-12-09)

`import-dryrun.sh` against the live Sunshine account (269314582841), `01-storage.yaml`: change set created,
six resources (three buckets, three bucket policies) all `Import`, no replacement, no property differences.
Not executed; the change set and the empty review stack were deleted and the buckets were checked afterwards.
All six templates also pass `aws cloudformation validate-template` after adding `Retain` policies to every
resource. (`cfn-lint` was not available on this machine for the re-check, so re-run it before merging.)

## Stack 1 real import (2026-12-09)

`sunshine-ledger-storage` imported into Sunshine (269314582841): change set reviewed (six `Import`, no
replacement), executed, stack `IMPORT_COMPLETE`. A second UPDATE change set (no resource changes) restored the
Outputs; the five `sunshine-ledger-storage-*` exports now exist for stacks 2 and 4. Bucket policy, versioning,
encryption, lifecycle, Object Lock and public-access settings were compared before and after: identical, except
the order of two keys inside one CloudTrail bucket policy condition (semantically the same). CloudTrail still
delivering, `sunshine-ledger-api-down` OK, latest nightly dump present. Drift detection was not run.

## Stack 2 real import (2026-12-09)

`sunshine-ledger-security` imported into Sunshine (269314582841) after a clean dry run (six `Import`, no
replacement): KMS key and alias, CloudTrail trail, three IAM users. The template's key policy was checked against
the live one first (identical default policy). Before/after snapshots: KMS key, policy, aliases and tags
identical; the three users' inline policies, attached policies, groups and the three active access keys identical;
the trail unchanged apart from CloudFormation's added `aws:cloudformation:*` tags and a re-ordered event selector.
Trail still logging, no delivery error. Outputs restored by a second update with no resource changes.

## Stack 3 real import (2026-12-09)

`sunshine-ledger-monitoring` imported into Sunshine after a clean dry run (14 `Import`). `AWS::SNS::TopicPolicy` is
not importable: imported the other 14 with `drop-resources.py`, then a full-template UPDATE added the two topic
policies (and Outputs): exactly two `Add`, no `Modify`. Live Lambda code differed from the repo source only in the
docstring header (functionally identical); runtime, handler, timeout, memory, arch and env vars matched. Standby tag
`automation=disabled` was set for the duration and removed afterwards (verified: no tag, instance stopped, mode
refresh). Alarm stayed OK throughout. Before/after snapshots (alarms, health check, roles, log group, function,
schedule, rule, subscriptions, topics): identical except CloudFormation tags and the uptime-alerts topic policy's
Sid/Version/Id (same permissions). One failed attempt: a change set created with unfilled `${ACCOUNT}` placeholders
FAILED validation and was discarded without effect.



## Stack 4 real import (2026-12-09)

`sunshine-ledger-standby` imported into Sunshine after a clean dry run (11 `Import`, no replacement; the Lambda
permission dropped, as that type is not importable). Preconditions checked: instance stopped, `standby-mode=refresh`,
alarm OK, control Lambda code identical to the repo, config and env vars matching. Pinned `ImageId` to the live AMI.
`automation=disabled` set for the duration and removed afterwards (verified). Completing UPDATE: one `Add` (the
Lambda permission), instance untouched. Before/after snapshots of instance (type, AMI, subnet, SGs, profile, IMDS,
volumes, termination protection, shutdown behaviour, UserData hash, tags), SG, volume, four roles + policies,
instance profile, log group, function config, subscription and schedule: identical apart from CloudFormation's own
tags and the second (equivalent) Lambda invoke statement. Known mismatch: live UserData clones
`feat/pilot-light-standby`, the template uses the `StandbyGitRef` parameter (`main`).
\n

## Stack 5 real import (2026-12-09)

`sunshine-ledger-status` imported into Sunshine after a clean dry run (8 `Import`; the Lambda permission dropped, as
that type is not importable). Preconditions: Lambda code identical to the repo, config matching, live distribution
config matching the template. Completing UPDATE: one `Add` (the Lambda permission). Before/after: distribution
config and tags, OAC, role, log group, function config, rule and targets identical; bucket, function and tags differ
only by CloudFormation's own tags; Lambda policy gained the permission statement. The public status page returned
200 before, during and after and its `generated_at` kept advancing. No standby tag was needed (nothing here touches
the alarm or the standby).



## Stack 6 real import (2026-12-09)

`06-cost-guardrails.yaml` was split: the Cost Explorer anomaly monitor and subscription (importable) stay in 06 and
were imported as `sunshine-ledger-cost-anomaly` (2 `Import`, no other changes); the budget and budget action
(`AWS::Budgets::Budget` is not supported for import, the action depends on it) moved to `07-budget-guardrails.yaml`,
create-only. Monitor and subscription JSON identical before and after; drift check IN_SYNC. Live budget
`sunshine-ledger-monthly` ($200) and its action (stops `i-03091be8f8e6ee682` at 100%, AUTOMATIC) verified armed.

## Drift detection (2026-12-09)

storage, status, cost-anomaly: IN_SYNC. security: detection fails because the org SCP denies `iam:GetLoginProfile` on
the three IAM users (cannot be checked). monitoring: health check tags (`Name=sunshine-ledger-api-home`,
`project`) and the AWS Health rule description were changed live; the template now matches (not yet deployed; it is
a no-op for the live resources). The Lambda subscription on the uptime topic belongs to the standby stack, so that
drift is just the inline-subscription view. standby: UserData differs (live clones `feat/pilot-light-standby`,
template uses `main`; only runs on first boot) and the security group egress rule has no description live. Accepted.
