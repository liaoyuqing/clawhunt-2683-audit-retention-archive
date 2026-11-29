"""Audit retention and archiving service (order 2683).

Online audit records are kept for a configurable retention window (default 18
months). Older months are archived into compressed files that carry the hash
chain's first and last value plus a verification report; the online partitions
are then dropped by the archive job role.
"""
