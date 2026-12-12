pub fn by_tag<'a>(notes: &'a [String], tag: &str) -> Vec<&'a String> {
    let needle = format!("#{tag}");
    notes.iter().filter(|n| n.contains(&needle)).collect()
}
