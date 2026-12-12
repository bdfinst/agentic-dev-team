mod search;
mod store;

use anyhow::Result;

fn main() -> Result<()> {
    let notes = store::list()?;
    for note in search::by_tag(&notes, "todo") {
        println!("{note}");
    }
    Ok(())
}
