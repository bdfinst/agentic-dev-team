use anyhow::Result;
use std::fs;

pub fn list() -> Result<Vec<String>> {
    let mut notes = Vec::new();
    for entry in fs::read_dir("notes")? {
        notes.push(fs::read_to_string(entry?.path())?);
    }
    Ok(notes)
}
