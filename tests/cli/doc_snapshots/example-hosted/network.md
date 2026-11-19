<!-- network/index.md -->
# Network

## Segments

```mermaid
flowchart LR
  segment_guest["guest<br/>guest<br/>192.0.2.64/26"]
  segment_office["office<br/>internal<br/>192.0.2.0/26<br/>2001:db8:3:10::/64"]
  classDef segment fill:#eef6ff,stroke:#3b82f6
  class segment_guest,segment_office segment
```

| Segment | Role | Prefix | IPv6 | Gateway |
|---|---|---|---|---|
| guest | guest | 192.0.2.64/26 |  | 192.0.2.65 |
| office | internal | 192.0.2.0/26 | 2001:db8:3:10::/64 | 192.0.2.1 |
