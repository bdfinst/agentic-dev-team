# Small checklist

## Core

| Name | Side | Evidence |
| --- | --- | --- |
| Consumer reads only | consumer | A test checks that expectations name only read parts. |
| Provider serves contract | provider | A test calls each operation and checks the body. |
| Contract has examples | both | Each operation holds an example. |

## REST

| Name | Side | Evidence | Requirements |
| --- | --- | --- | --- |
| Responses are closed | provider | A lint rule fails an open response schema. | P-2 |
| Requests conform | consumer | A test checks each request against the spec. | C-1 |
| Client tolerates extra field | consumer | A test serves an extra field and expects no failure. | C-3 |
