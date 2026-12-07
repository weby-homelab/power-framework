//! Binary integration tests for `power` CLI and `power mcp-proxy` stdio bridge.
#![forbid(unsafe_code)]

use std::io::{BufRead as _, BufReader, Write as _};
use std::os::unix::net::UnixListener;
use std::process::{Command, Stdio};
use std::time::Instant;

use serde_json::{Value, json};
use tempfile::TempDir;

#[test]
fn power_cli_mcp_proxy_roundtrip_and_fast_startup() {
    let tmp = TempDir::new().expect("tempdir");
    let sock_path = tmp.path().join("powerd.sock");
    let listener = UnixListener::bind(&sock_path).expect("bind mock powerd UDS");

    let server_thread = std::thread::spawn(move || {
        let (stream, _) = listener.accept().expect("accept");
        let mut reader = BufReader::new(stream.try_clone().expect("clone"));
        let mut writer = stream;
        let mut line = String::new();

        while reader.read_line(&mut line).expect("read") > 0 {
            let req: Value = serde_json::from_str(line.trim()).expect("req json");
            assert_eq!(req["method"], json!("mcp"));
            let rpc_method = req["params"]["method"].as_str().expect("rpc method");
            let resp = match rpc_method {
                "initialize" => json!({
                    "id": req["id"],
                    "ok": true,
                    "result": {
                        "jsonrpc": "2.0",
                        "id": req["params"]["id"],
                        "result": {"protocolVersion": "2026-07-28"}
                    },
                    "trace_id": "0123456789abcdef0123456789abcdef"
                }),
                "notifications/initialized" => json!({
                    "id": req["id"],
                    "ok": true,
                    "result": {
                        "jsonrpc": "2.0",
                        "id": null,
                        "result": {}
                    },
                    "trace_id": "0123456789abcdef0123456789abcdef"
                }),
                "tools/list" => json!({
                    "id": req["id"],
                    "ok": true,
                    "result": {
                        "jsonrpc": "2.0",
                        "id": req["params"]["id"],
                        "result": {"tools": [{"name": "system_health"}]}
                    },
                    "trace_id": "0123456789abcdef0123456789abcdef"
                }),
                other => panic!("unexpected rpc method {other}"),
            };
            writeln!(writer, "{resp}").expect("write resp");
            writer.flush().expect("flush");
            line.clear();
        }
    });

    let bin = env!("CARGO_BIN_EXE_power");
    let t0 = Instant::now();
    let help_out = Command::new(bin).arg("--help").output().expect("help");
    assert!(help_out.status.success());
    let help_elapsed = t0.elapsed();
    assert!(
        help_elapsed.as_millis() < 200,
        "unexpectedly slow CLI cold start: {help_elapsed:?}"
    );

    let mut child = Command::new(bin)
        .args(["--socket", sock_path.to_str().expect("utf8"), "mcp-proxy"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .expect("spawn power mcp-proxy");

    let mut stdin = child.stdin.take().expect("stdin");
    let mut stdout = BufReader::new(child.stdout.take().expect("stdout"));

    writeln!(
        stdin,
        "{}",
        json!({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    )
    .expect("write init");
    writeln!(
        stdin,
        "{}",
        json!({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
    )
    .expect("write initialized notification");
    writeln!(
        stdin,
        "{}",
        json!({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    )
    .expect("write list");
    drop(stdin);

    let mut l1 = String::new();
    let mut l2 = String::new();
    stdout.read_line(&mut l1).expect("read l1");
    stdout.read_line(&mut l2).expect("read l2");

    let v1: Value = serde_json::from_str(l1.trim()).expect("v1");
    let v2: Value = serde_json::from_str(l2.trim()).expect("v2");
    assert_eq!(v1["result"]["protocolVersion"], json!("2026-07-28"));
    assert_eq!(v2["result"]["tools"][0]["name"], json!("system_health"));

    let status = child.wait().expect("wait proxy");
    assert!(status.success());
    server_thread.join().expect("server thread");
}
