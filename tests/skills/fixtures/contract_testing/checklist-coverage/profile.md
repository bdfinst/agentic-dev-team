# Small REST profile

## Test types

| Test type | Requirements | Checklist items | Gating |
| --- | --- | --- | --- |
| Spec lint | P-2 | [Responses are closed](../checklist.md) | pre-merge |
| Provider conformance | None | None | pre-merge |
| Consumer request validation | C-1 | [Requests conform](../checklist.md) | pre-merge |
| Consumer tolerance | C-3 | [Client tolerates extra field](../checklist.md) | pre-merge |

## Core checklist items

| Core item | Test type |
| --- | --- |
| Consumer reads only | Consumer tolerance |
| Provider serves contract | Provider conformance |
| Contract has examples | Spec lint |
