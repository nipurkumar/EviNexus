# Coordinated recovery validation

## Objective

Evaluate whether synthetic forensic records and their
associated versioned objects can be restored into a
separate local recovery environment while preserving
integrity and provenance.

## Results

| Validation | Result |
|---|---|
| Backup checksum verification | 5/5 passed |
| PostgreSQL logical restoration | Passed |
| Object-storage restoration | Passed |
| Original evidence objects | 2/2 recovered |
| Derived artifacts | 2/2 recovered |
| Exact object version identifiers | 4/4 matched |
| Independent SHA-256 verification | 4/4 matched |
| Object byte lengths | 4/4 matched |
| Ledger streams | 4 restored |
| Ledger events | 125 restored |
| Signed checkpoint verification | Operator-reported pass |
| Published report snapshot integrity | Matched |
| Accepted custody transfer | Preserved |
| Completed acquisitions | 2/2 |
| Finished operational jobs | 7/7 |
| Restored session revocation | 52/52 |
| Original deployment restart | Passed |

## Recovery duration

The measured restoration and verification exercise
took 23 minutes and 47 seconds.

This measurement includes manual restoration and
verification. It does not establish a production
recovery time objective or recovery point objective.

## Limitations

- Synthetic data and isolated local infrastructure only.
- Experimental same-image object-storage recovery.
- Full application startup against the restored
  environment was not demonstrated.
- Active legal hold and interrupted-job recovery
  remain untested.
- Independent backup failure-domain protection and
  checkpoint authority remain unvalidated.
- Production disaster recovery readiness is not established.

## Conclusion

Core local synthetic data recovery checks passed.
The original deployment restarted successfully.

These results demonstrate sampled recovery behavior,
not certified forensic or production disaster recovery
capabilities.
