# Hermes backup lifecycle

This isolated workflow owns only seven-day expiration of **noncurrent** object versions beneath `restic/default/` in the existing default-profile backup bucket, AWS account `458806987020`, region `us-east-1`.

Current Restic chunks are never expired or transitioned by this rule. Restic's separately scheduled 30-daily `forget`/`prune` policy determines which current objects are no longer referenced. S3 versioning can retain those removed objects as noncurrent versions; this lifecycle rule eventually reclaims their bytes after seven days noncurrent. Expiration is asynchronous, so policy deployment is not proof of immediate bill reduction.

## Deployment

- GitHub Actions only: **Hermes backup lifecycle**, manual dispatch on `main`, operation `plan` or `apply`.
- Pull requests run isolated unit tests only, without AWS credentials. They never deploy infrastructure.
- Existing repository AWS secret bindings are reused, not copied, replaced or printed. The script verifies the actual caller account and expected bucket owner before mutation and refuses application outside this exact manual main-branch workflow.
- Application reads and preserves every unrelated lifecycle rule and the existing transition-size setting. It detects a configuration change immediately before writing and verifies the complete returned configuration afterward. S3 does not expose conditional lifecycle writes; the workflow serializes its own deployments, while the readback catches conflicting external changes.
- Inspect the uploaded `hermes-backup-lifecycle-receipt` and independently read the live bucket configuration after success. No local Terraform/SDK application is part of this procedure.

## Verification

Run `python -m unittest discover -s hermes-backup -v` for offline policy tests. The CLI defaults to read-only planning; no application occurs without `--apply` and the expected Actions context. The seven-day rule has no current-object `Expiration`, transition, blanket bucket filter or retained-version-count exemption.

The existing Windows backup remains daily at 03:30 local. Native Restic retention runs Sunday 06:00 local; it preserves the latest 30 represented daily restore points and all shared chunks they reference. Those jobs and any legacy archive expiry are separate from this deployment.

## Older experiments

SageMaker Studio, SageMaker Pipelines and MLflow source remain in their original project directories. The original combined `on-pull-request.yml` deployment workflow was disabled by owner direction on December 19, 2026, rather than deleting reusable code. A read-only scan of all 17 enabled SageMaker regions found no Studio domains or MLflow tracking servers to retire. This backup workflow does not plan, apply, destroy or depend on those experimental stacks, and it cannot enable their old workflow.

To remove or alter this rule, obtain the specific retention decision, change this isolated configuration and deploy through its workflow. Do not replace it with age expiry of current repository objects or delete snapshot data manually.
