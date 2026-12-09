# Sunshine Ledger AWS templates (CloudFormation)

Written 2026-12-01 from the live account (269314582841, us-east-2) and `docs/AWS_INVENTORY.md`, for the
"$100 gate" criterion that the AWS setup exists as templates (Todoist `6j5J6RJFjMrXv2RG`). The resources were
built by hand first, so these templates **describe what exists**. They pass cfn-lint (clean) and cfn-guard
(findings triaged in `VALIDATION.md`), and **all six stacks were built from scratch in the empty Lab project
(account 161160658418) and exercised** (see `VALIDATION.md`). They have **not** been imported into the live
Sunshine account.

## Stacks, in deploy order

| # | File | Contents | Needs |
|---|---|---|---|
| 1 | `01-storage.yaml` | Backups bucket, Object Lock evidence vault, CloudTrail log bucket | none |
| 2 | `02-security-audit.yaml` | KMS evidence-signing key, CloudTrail trail, the three IAM users | 1 |
| 3 | `03-monitoring.yaml` | SNS topics, Route 53 health check, uptime-bridge Lambda, schedule, alarms, AWS Health rule | none |
| 4 | `04-standby.yaml` | Standby EC2 + roles, control Lambda, weekly refresh, budget-stop role | 1, 3 |
| 5 | `05-status-page.yaml` | Status bucket, CloudFront, publisher Lambda and schedule | none |
| 6 | `06-cost-guardrails.yaml` | Cost Anomaly Detection monitor + daily email (imported as `sunshine-ledger-cost-anomaly`) | none |
| 7 | `07-budget-guardrails.yaml` | Monthly budget + stop-standby action. **Create-only**: not importable, so the live ones are unmanaged | 4 |

Stack names default to `sunshine-ledger-storage`, `-monitoring` and `-standby`; the dependent stacks take
those names as parameters.

## Package, validate, deploy

Stacks 3, 4 and 5 point `Code:` at local source directories, so package them first:

```bash
export AWS_PROFILE=sunshine-ledger AWS_REGION=us-east-2
aws cloudformation package --template-file 03-monitoring.yaml --s3-bucket <artifact bucket> --output-template-file /tmp/03.packaged.yaml
```

An artifact bucket is the only thing the templates do not create; use any private bucket (do not use the
Object Lock evidence vault). Deploy with `--capabilities CAPABILITY_NAMED_IAM` (stacks 2, 3, 4, 5).

## Important: these resources already exist

Fixed physical names (buckets, roles, alarms, the trail, the standby's roles) mean a plain `create-stack`
will fail with "already exists". Adopting the live resources into stacks is a **resource import**
(`create-change-set --change-set-type IMPORT`, with `DeletionPolicy` set on every imported resource, which
the stateful ones already have). Do that stack by stack, in the order above, and:

* set the standby tag `automation=disabled` first (RUNBOOK incident 2026-11-26) and put it back after;
* do not import the standby instance while it is running a failover;
* never delete the evidence vault stack: the bucket is `Retain` and Object Lock cannot be turned off.

The from-scratch build was proven in the Lab project (see `VALIDATION.md`). Every resource now sets
`DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain` (imports require a `DeletionPolicy`; it is also the
safe default here, but note that deleting a stack now leaves its resources behind).

**Dry run first.** `import-dryrun.sh` creates the IMPORT change set, prints what CloudFormation would do,
then deletes the change set and the empty review stack. It never executes anything:

```bash
AWS_PROFILE=sunshine-ledger AWS_REGION=us-east-2 ./import-dryrun.sh sunshine-ledger-storage 01-storage.yaml import/01-storage.json
```

* **Stack 1 is IMPORTED in the live Sunshine account (2026-12-09)**: `sunshine-ledger-storage`, import then a
  second update that restored the Outputs (no resource changes). The import re-applied the template's
  bucket policies: configuration of all three buckets was identical before and after except key order inside one
  CloudTrail-bucket policy condition (same keys and values). Trail delivery, the alarm and nightly backups were
  unaffected.
* **Stack 2 is IMPORTED too (2026-12-09)**: `sunshine-ledger-security` (KMS key + alias, CloudTrail trail, three
  IAM users), same procedure (dry run, import, restore Outputs). Run the dry run with
  `KMS_KEY_ID=<key id> ./import-dryrun.sh sunshine-ledger-security 02-security-audit.yaml import/02-security-audit.json`.
  Before/after comparison: key + policy, all three users' inline policies, attached policies and access keys
  identical; the trail only gained CloudFormation's own tags and one event selector changed position. Stacks 3 to 6
  are not imported yet.
* **Stack 3 is IMPORTED too (2026-12-09)**: `sunshine-ledger-monitoring` (SNS topics + subscriptions, Route 53
  health check, bridge Lambda, log group, two roles, schedule, three alarms, AWS Health rule). Lessons:
  `AWS::SNS::TopicPolicy` **cannot be imported**, so `drop-resources.py` builds a reduced template + identifier
  list for the import, then a normal UPDATE with the full template adds the two topic policies (re-creating them;
  the template policies were checked against the live ones first). Identifier keys differ by type: SNS
  subscription and EventBridge rule take `Arn`. Package first (`aws cloudformation package ... --s3-bucket
  sunshine-ledger-cfn-artifacts-<account>`), and fill placeholders (the helper does; manual change sets must too).
  Set the standby tag `automation=disabled` before and **remove it after** (done). Before/after snapshots of every
  resource were identical apart from CloudFormation's own tags and the uptime-alerts topic policy's statement ID
  and version string (same permissions). 
* **Stack 4 is IMPORTED too (2026-12-09)**: `sunshine-ledger-standby` (standby instance, SG, four roles, instance
  profile, control Lambda + log group, SNS-to-Lambda subscription, weekly refresh schedule). Pass the live VPC and
  subnet (`import/04-parameters.json`). Lessons: `AWS::Lambda::Permission` is not importable (dropped for the
  import, added by the follow-up update; the original `sns-uptime-alerts` statement stays, so there are now two
  equivalent invoke statements, which is harmless); `drop-resources.py` also strips a `DependsOn` on a dropped
  resource; `ImageId` is now **pinned** to the live AMI (`ami-09cdee81def788c75`) because the old SSM "latest
  Ubuntu" default would plan an instance replacement on the next update. **Known mismatch:** the live instance's
  first-boot UserData clones `feat/pilot-light-standby`, while the template clones `${StandbyGitRef}` (`main`). The
  import left the live UserData untouched (hash identical before and after) and it only runs on first boot, so
  nothing changes now, but a rebuilt instance would follow the template. Safeguards used: `automation=disabled` set
  before and removed after (verified). 
* **Stack 5 is IMPORTED too (2026-12-09)**: `sunshine-ledger-status` (status bucket + policy, CloudFront OAC and
  distribution, publisher role, log group, Lambda, 15-minute rule). `AWS::Lambda::Permission` dropped for the import
  and added by the follow-up update (exactly one `Add`). The CloudFront distribution and OAC configs were identical
  before and after, the public page kept answering 200 throughout and kept refreshing. Identifier keys: distribution
  and OAC use `Id`; the rule uses `Arn`.
* **Stack 6 is IMPORTED (2026-12-09)** as `sunshine-ledger-cost-anomaly` (anomaly monitor `MonitorArn`, subscription
  `SubscriptionArn`). `AWS::Budgets::Budget` is not supported for import and the budget action depends on it, so they
  were split out to `07-budget-guardrails.yaml` (create-only; the live budget `sunshine-ledger-monthly` and its action
  stay hand-made and unmanaged). A failed import dry run also showed the template must list exactly the resources in
  the import file.
* **Stack 1 dry run passed on 2026-12-09:** all six resources show `Import`, no replacement, no property
  differences. Nothing was executed.
* An import change set **cannot add `Outputs`**, so the script strips them. After the real import, run a normal
  update with the full template to add them back.
* Stacks 2 and 4 read stack 1 and 3's `Outputs` with `Fn::ImportValue`, so stack 1 must be really imported and
  then updated (Outputs restored) before stack 2 can be dry-run. Order: import 1, update 1, then 2, and so on.
* Stacks 3, 4 and 5 need `aws cloudformation package` first (local Lambda code); the artifact bucket must not
  be the evidence vault.
* `import/NN-*.json` lists each resource's physical identifier (`${ACCOUNT}` and `${REGION}` are filled in).
  Only `01-storage.json` exists so far; the others are still to write and to check against what each resource
  type accepts as an import identifier. Some types (for example Lambda permissions, budget actions) may not be
  importable and would then need to be left out of the stack or recreated.

## Not in these templates

* Cognito dev pool `us-east-2_IDPul5NQZ`, SES identity `bernalfieldworks.com` (its DNS records are at Hostinger), SES configuration set and account settings.
* SSM parameters `/sunshine-ledger/prod/env/*` (31 SecureStrings: values are secrets, set with `scripts/sync-env.sh ssm-push`) and `/sunshine-ledger/dev/cognito/*`.
* IAM access keys and SMTP credentials (created and rotated by hand by 2027-02-23).
* Per-project spend limits (set in AWS Settings by a project owner).
* CloudWatch log groups, which Lambda creates on first run.
* Runtime schedules named `sunshine-standby-*` that the control Lambda creates itself.
* The old account 104402277727 (being retired).
