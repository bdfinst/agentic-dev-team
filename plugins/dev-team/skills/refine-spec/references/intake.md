# Intake

Loaded by `SKILL.md` steps 2 to 5. `classify_spec_input.py` decides every case here. This file says what to do with its result.

## Classification

`classify_spec_input.py --args-file D/args.txt --work-dir D` reads the argument from the file and decides what each token is: inline prose, a file, a directory of `.feature` files, or a GitHub issue URL.

- On exit 0 it writes `D/sources.json` and the text of every source that needs no loading. It prints one `Sources:` line.
- On exit 2 it refuses the whole argument. It writes nothing. Each refusal names the token and, when it can, a ready-to-copy fix.

Relay the refusals as printed. Do not reword them, and do not guess a fix on the user's behalf. Dispatch nothing and write no report.

## Loading

Read `D/sources.json`. Each source has an `id`, a `label`, a `load` value, and a `text_path` relative to `D`.

| `load` | What to do |
| --- | --- |
| `none` | Nothing. The text is already in `D`. |
| `pdf` | Read the file named by `label` with `Read`. Write the text to `D/<text_path>`. |
| `issue` | Run `fetch_issue.py` with the `label` as the reference. |

Attempt every PDF and every issue, even after one fails. A later check reports all the failures at once.

### PDF

1. Read the file in chunks of at most 20 pages: pages `1-20`, then `21-40`, and so on, until the last page. A chunk with no text does not end the loop. Stop when `Read` reports that the range is past the end of the file.
2. Transcribe the text of every page in order. Do not summarize, translate, or correct it.
3. Write the transcription to `D/<text_path>` with `Write`. Write nothing when no page has text. The check after loading reports the missing text.

Citations from a PDF are checked against this transcription, not against the PDF bytes.

### Issue

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/refine-spec/scripts/fetch_issue.py" --issue <label> --out D/<text_path>
```

On failure the script writes no text. It records the cause and the remedy next to the text path, prints them, and exits 2. Carry on to the next source.

## Post-load check

`classify_spec_input.py --check-loaded D` lists every source whose text is missing or blank, each with a cause and a remedy, in one message. On exit 2, relay that message and stop. Dispatch nothing and write no report.
