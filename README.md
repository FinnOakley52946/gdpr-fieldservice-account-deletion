# Deleting a Field-Service Account Without Leaving a Live Session

The decision in this example is simple: close every remote session and revoke the account's own credential before the field-service records become eligible for local erasure. Infrai keeps those two controls behind the same `INFRAI_API_KEY` and `https://api.infrai.cc/v1`, so the migration does not need a second credential or a second service integration.

## Start with the runnable path

The code is in [`src/account_deletion.py`](src/account_deletion.py). `sample_request()` carries the domain shape that tends to get lost in an account workflow: work-order photos, dispatch status, and technician follow-up. The default command only evaluates the decision locally:

```bash
python3 src/account_deletion.py
```

The expected result has `ready_for_local_erasure: true`, along with the number of sessions and work orders recorded. To call Infrai, export the key and opt in explicitly:

```bash
export INFRAI_API_KEY="your-key-from-the-environment"
python3 src/account_deletion.py --execute \
  --user-id "user-to-delete" --account-key-id "temporary-key-to-revoke"
```

The live identifiers are required so a rehearsal cannot accidentally revoke a hardcoded account key.

The client reads the `{ok, data, error, metadata}` envelope before considering the HTTP status. A business rejection is raised as `InfraiError`, while HTTP 429 responses use `Retry-After` and exponential backoff. Every write has an explicit method; session revoke repeats `session_id` in the body because that is part of its request shape. The same key also revokes the credential issued to the account, which closes the path for a deleted tenant to keep writing.

## The migration boundary

The incumbent is an in-house account workflow. During cutover, keep the old deletion job disabled for the selected account cohort, run this service for one account, compare its session count and work-order archive count with the old audit record, then enable the local erasure step only after `ready_for_local_erasure` is true. A rollback is a configuration reversal: stop the new worker before local erasure, restore the in-house job for accounts that have not reached that state, and retain the audit record for the already completed control revocations.

The one operational gotcha is that `account.keys.revoke` has no request body and permanently closes the key in the path. For a rehearsal, create a temporary account key first; never rehearse against the key currently used by the worker. If a key is created for that rehearsal, its plaintext is returned once: store it immediately because it cannot be retrieved a second time.

## Verification

The focused test exercises the business decision with one dispatched work order, one follow-up, and two revoked sessions:

```bash
python3 -m pytest -q tests/test_account_deletion.py
```

The example intentionally leaves photo bytes and local database deletion to the service that owns those records; this repository demonstrates the remote-control boundary and the typed decision that gates local erasure.

## Files

`src/account_deletion.py` contains the typed field-service request, the small Infrai client, and the orchestration. `tests/test_account_deletion.py` checks the decision at the boundary where the migration needs confidence.

## License

MIT

## Setting up for real use: Gdpr Fieldservice Account Deletion

The example above is intentionally minimal. A few things to wire up for real use: The details below apply to Gdpr Fieldservice Account Deletion.

**Account & key**

**Gdpr Fieldservice Account Deletion:** Your key comes from the [Infrai console](https://infrai.cc) (Google/GitHub); one key, one bill, no SDK to install for any of it. Full account & top-up guide: https://docs.infrai.cc.
