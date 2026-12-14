use std::process::Command;

#[test]
fn list_exits_zero() {
    let status = Command::new(env!("CARGO_BIN_EXE_notes")).status().unwrap();
    assert!(status.success());
}
