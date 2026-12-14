# Spec: Upload validator

## Acceptance criteria

1. An upload of an allowed type within the size limit returns status 201 and the stored file names.
2. An upload larger than 5242880 bytes returns status 413 with error "file too large".
3. A file type other than png, jpg or pdf returns status 415 with error "type not allowed".
4. A request with more than 3 files returns status 400 with error "too many files".
5. A stored file name is lower-case with spaces replaced by hyphens.
6. A stored file name is cut to 100 characters, keeping its extension.
7. `describe_size(size_bytes)` returns the size in whole kilobytes, rounded up, as text of the form `<n> KB`.

## Scenarios

```gherkin
Scenario: An oversized upload is refused
  Given a png file one byte larger than the limit
  When it is uploaded
  Then the response status is 413 with error "file too large"

Scenario: A long file name is cut but keeps its extension
  Given a png file whose name is 150 characters long
  When it is uploaded
  Then the stored name is 100 characters long and ends in ".png"
```

## Plan — files to change

- `src/upload_validator.py` — implement validation, naming and size text.
- `tests/test_upload_validator.py` — cover all seven criteria and both scenarios.
