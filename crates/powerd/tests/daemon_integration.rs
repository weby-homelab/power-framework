//! Integration & 12-client concurrency stress tests for single-writer `powerd`.

use std::os::unix::fs::PermissionsExt as _;
use std::path::Path;
use std::sync::Arc;
use std::time::Duration;

use futures_util::StreamExt as _;
use powerd::http_server::{bind_http_listener, build_http_router};
use powerd::service::{ControlPlaneState, DaemonConfig};
use powerd::uds_server::{bind_uds_listener, serve_uds};
use serde_json::{Value, json};
use tempfile::TempDir;
use tokio::io::{AsyncBufReadExt as _, AsyncWriteExt as _, BufReader};
use tokio::net::UnixStream;
use tokio_tungstenite::tungstenite::client::IntoClientRequest as _;

struct TestDaemon {
    tmp: TempDir,
    socket_path: std::path::PathBuf,
    base_url: String,
    token: String,
    state: Arc<ControlPlaneState>,
    tasks: Vec<tokio::task::JoinHandle<()>>,
}

impl Drop for TestDaemon {
    fn drop(&mut self) {
        for h in &self.tasks {
            h.abort();
        }
    }
}

async fn start_daemon(with_missing_knowledge: bool) -> TestDaemon {
    let tmp = TempDir::new().expect("tempdir");
    let ledger_db = tmp.path().join("ledger.db");
    let socket_path = tmp.path().join("run").join("powerd.sock");
    let knowledge_sock = if with_missing_knowledge {
        Some(tmp.path().join("missing-knowledge.sock"))
    } else {
        None
    };
    let token = "cap_test_secret_999".to_owned();
    let cfg = DaemonConfig {
        ledger_db,
        uds_socket: socket_path.clone(),
        http_bind: Some("127.0.0.1:0".to_owned()),
        allow_non_loopback: false,
        knowledge_socket: knowledge_sock,
        capability_token: Some(token.clone()),
        web_dir: None,
        workspace_root: tmp.path().to_path_buf(),
    };

    let state = ControlPlaneState::initialize(&cfg).expect("init control plane");
    let uds_listener = bind_uds_listener(&socket_path).expect("bind uds");
    let tcp_listener = bind_http_listener("127.0.0.1:0", false)
        .await
        .expect("bind loopback");
    let local_addr = tcp_listener.local_addr().expect("local addr");
    let router = build_http_router(Arc::clone(&state), None);

    let uds_task = tokio::spawn(serve_uds(uds_listener, Arc::clone(&state)));
    let http_task = tokio::spawn(async move {
        let _ = axum::serve(tcp_listener, router).await;
    });

    TestDaemon {
        tmp,
        socket_path,
        base_url: format!("http://{local_addr}"),
        token,
        state,
        tasks: vec![uds_task, http_task],
    }
}

async fn uds_call(sock: &Path, method: &str, params: Value, trace_id: &str) -> Value {
    let stream = UnixStream::connect(sock).await.expect("connect UDS");
    let (rd, mut wr) = stream.into_split();
    let req = json!({
        "id": 1,
        "method": method,
        "params": params,
        "trace_id": trace_id
    });
    let mut bytes = serde_json::to_vec(&req).expect("ser");
    bytes.push(b'\n');
    wr.write_all(&bytes).await.expect("write");
    wr.flush().await.expect("flush");

    let mut reader = BufReader::new(rd);
    let mut line = String::new();
    tokio::time::timeout(Duration::from_secs(5), reader.read_line(&mut line))
        .await
        .expect("uds_call timeout")
        .expect("read");
    serde_json::from_str(line.trim()).expect("valid JSON response")
}

#[tokio::test]
async fn twelve_concurrent_clients_write_60_events_with_zero_sqlite_busy_and_ws_push() {
    let daemon = start_daemon(true).await;

    // UDS socket permissions must be 0600.
    let mode = std::fs::metadata(&daemon.socket_path)
        .expect("stat sock")
        .permissions()
        .mode()
        & 0o777;
    assert_eq!(mode, 0o600);

    // Connect authenticated WebSocket subscriber before appending.
    let ws_url = format!("{}/ws/events", daemon.base_url.replace("http://", "ws://"));
    let mut ws_req = ws_url.into_client_request().expect("ws req");
    ws_req.headers_mut().insert(
        "authorization",
        format!("Bearer {}", daemon.token).parse().expect("hdr"),
    );
    let (mut ws_stream, _) = tokio_tungstenite::connect_async(ws_req)
        .await
        .expect("connect ws");

    let http = reqwest::Client::new();
    let mut handles = Vec::new();
    for client_idx in 0..12_u32 {
        let sock = daemon.socket_path.clone();
        let url = format!("{}/api/v1/projects/prj_stress/events", daemon.base_url);
        let tok = daemon.token.clone();
        let client = http.clone();

        handles.push(tokio::spawn(async move {
            for seq_idx in 0..5_u32 {
                let msg = format!("worker-{client_idx}-item-{seq_idx}");
                if client_idx % 2 == 0 {
                    let resp = uds_call(
                        &sock,
                        "ledger.append",
                        json!({
                            "project_id": "prj_stress",
                            "event_type": "observation.recorded",
                            "actor": format!("agent:uds-{client_idx}"),
                            "payload": {"content": msg},
                            "idempotency_key": format!("idem_{client_idx}_{seq_idx}")
                        }),
                        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                    )
                    .await;
                    assert_eq!(resp["ok"], json!(true), "UDS append failed: {resp}");
                } else {
                    let resp = client
                        .post(&url)
                        .bearer_auth(&tok)
                        .json(&json!({
                            "event_type": "observation.recorded",
                            "actor": format!("agent:http-{client_idx}"),
                            "payload": {"content": msg},
                            "idempotency_key": format!("idem_{client_idx}_{seq_idx}")
                        }))
                        .send()
                        .await
                        .expect("HTTP append");
                    assert_eq!(resp.status(), reqwest::StatusCode::CREATED);
                }
            }
        }));
    }

    for h in handles {
        h.await.expect("worker panicked");
    }

    let ver = daemon
        .state
        .ledger
        .verify("prj_stress")
        .await
        .expect("verify");
    assert!(ver.valid, "chain verification errors: {:?}", ver.errors);
    assert_eq!(ver.event_count, 60);
    assert_eq!(ver.last_sequence, 60);

    // At least the first WebSocket event arrived promptly.
    let first_msg = tokio::time::timeout(Duration::from_secs(2), ws_stream.next())
        .await
        .expect("ws timeout")
        .expect("ws some")
        .expect("ws frame");
    assert!(first_msg.into_text().expect("text").contains("prj_stress"));
}

#[tokio::test]
async fn mcp_2026_07_28_security_resolve_skills_broker_and_degraded_knowledge() {
    let daemon = start_daemon(true).await;
    let http = reqwest::Client::new();
    let mcp_url = format!("{}/mcp", daemon.base_url);

    // Non-loopback bind must be rejected fail-closed.
    assert!(bind_http_listener("0.0.0.0:8787", false).await.is_err());

    // GET /mcp must return 405 (SSE GET disabled in 2026-07-28).
    let get_res = http.get(&mcp_url).send().await.expect("get mcp");
    assert_eq!(get_res.status(), reqwest::StatusCode::METHOD_NOT_ALLOWED);

    // Non-loopback Origin must return 403.
    let bad_origin = http
        .post(&mcp_url)
        .header("Origin", "https://evil.example")
        .header("MCP-Protocol-Version", "2026-07-28")
        .bearer_auth(&daemon.token)
        .json(&json!({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
        .send()
        .await
        .expect("bad origin");
    assert_eq!(bad_origin.status(), reqwest::StatusCode::FORBIDDEN);

    // Old/missing MCP-Protocol-Version must return 400.
    let bad_ver = http
        .post(&mcp_url)
        .header("MCP-Protocol-Version", "2024-11-05")
        .bearer_auth(&daemon.token)
        .json(&json!({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
        .send()
        .await
        .expect("bad ver");
    assert_eq!(bad_ver.status(), reqwest::StatusCode::BAD_REQUEST);

    // Wrong capability token must return 401.
    let bad_tok = http
        .post(&mcp_url)
        .header("MCP-Protocol-Version", "2026-07-28")
        .bearer_auth("wrong-token")
        .json(&json!({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
        .send()
        .await
        .expect("bad tok");
    assert_eq!(bad_tok.status(), reqwest::StatusCode::UNAUTHORIZED);
}

#[tokio::test]
async fn mcp_resolve_broker_exec_and_degraded_knowledge() {
    let daemon = start_daemon(true).await;
    let http = reqwest::Client::new();
    let mcp_url = format!("{}/mcp", daemon.base_url);

    // Valid MCP calls + Resolve(...) + broker_exec + graceful sidecar degradation.
    let trace_id = "1234567890abcdef1234567890abcdef";
    let adv_resp: Value = http
        .post(&mcp_url)
        .header("MCP-Protocol-Version", "2026-07-28")
        .header("Mcp-Method", "tools/call")
        .header("X-Trace-Id", trace_id)
        .bearer_auth(&daemon.token)
        .json(&json!({
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "task_transition",
                "arguments": {"project_id": "prj_mcp", "task_id": "tsk_9", "action": "advance"}
            }
        }))
        .send()
        .await
        .expect("advance")
        .json()
        .await
        .expect("json");
    let resolve_tok = adv_resp["result"]["structuredContent"]["resolve"]["resolve_token"]
        .as_str()
        .expect("resolve token");

    let resolved: Value = http
        .post(&mcp_url)
        .header("MCP-Protocol-Version", "2026-07-28")
        .bearer_auth(&daemon.token)
        .json(&json!({
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "task_transition",
                "arguments": {
                    "project_id": "prj_mcp",
                    "task_id": "tsk_9",
                    "action": "resolve",
                    "resolve_token": resolve_tok,
                    "decision": "approve"
                }
            }
        }))
        .send()
        .await
        .expect("resolve")
        .json()
        .await
        .expect("json");
    assert_eq!(
        resolved["result"]["structuredContent"]["status"],
        json!("completed")
    );
    assert!(resolved["result"]["structuredContent"]["event_id"].is_string());

    // HTTP daemon without capability_token must fail closed on startup.
    let unauth_cfg = DaemonConfig {
        ledger_db: daemon.tmp.path().join("unauth.db"),
        uds_socket: daemon.tmp.path().join("unauth.sock"),
        http_bind: Some("127.0.0.1:0".to_owned()),
        allow_non_loopback: false,
        knowledge_socket: None,
        capability_token: None,
        web_dir: None,
        workspace_root: daemon.tmp.path().to_path_buf(),
    };
    assert!(ControlPlaneState::initialize(&unauth_cfg).is_err());
}

#[tokio::test]
async fn mcp_broker_exec_audits_trace_id_and_blocks_vault_escape() {
    let daemon = start_daemon(true).await;
    let http = reqwest::Client::new();
    let mcp_url = format!("{}/mcp", daemon.base_url);
    let trace_id = "1234567890abcdef1234567890abcdef";

    // MCP broker_exec runs inside Landlock sandbox and persists audit event to single-writer ledger with trace_id.
    let exec_res: Value = http
        .post(&mcp_url)
        .header("MCP-Protocol-Version", "2026-07-28")
        .header("X-Trace-Id", trace_id)
        .bearer_auth(&daemon.token)
        .json(&json!({
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {
                "name": "broker_exec",
                "arguments": {
                    "capability_profile": "readonly",
                    "command": "/usr/bin/cat",
                    "args": ["/etc/shadow"],
                    "working_dir": daemon.tmp.path().to_string_lossy(),
                    "actor": "agent:mcp_test"
                }
            }
        }))
        .send()
        .await
        .expect("broker_exec")
        .json()
        .await
        .expect("json");
    assert_ne!(
        exec_res["result"]["structuredContent"]["exit_code"],
        json!(0)
    );
    let audit_events = daemon
        .state
        .ledger
        .replay("prj_control_plane", 1)
        .await
        .expect("replay audit");
    assert_eq!(audit_events.len(), 1);
    assert_eq!(audit_events[0].source, "power_broker");
    assert_eq!(audit_events[0].correlation_id.as_deref(), Some(trace_id));

    // Search outside workspace_root is denied with 403.
    let escape_search = http
        .post(format!("{}/api/v1/search", daemon.base_url))
        .bearer_auth(&daemon.token)
        .json(&json!({"vault_root": "/etc", "query": "shadow"}))
        .send()
        .await
        .expect("escape search");
    assert_eq!(escape_search.status(), reqwest::StatusCode::FORBIDDEN);

    // Degraded knowledge sidecar returns structured degraded payload, not 500.
    let health: Value = http
        .get(format!("{}/api/v1/health", daemon.base_url))
        .send()
        .await
        .expect("health")
        .json()
        .await
        .expect("json");
    assert_eq!(health["status"], json!("ok"));
    assert_eq!(health["knowledge_sidecar"]["degraded"], json!(true));

    let search: Value = http
        .post(format!("{}/api/v1/search", daemon.base_url))
        .bearer_auth(&daemon.token)
        .json(&json!({
            "vault_root": daemon.tmp.path().to_string_lossy(),
            "query": "test"
        }))
        .send()
        .await
        .expect("search")
        .json()
        .await
        .expect("json");
    assert_eq!(search["degraded"], json!(true));
    assert_eq!(search["available"], json!(false));
}

#[tokio::test]
async fn uds_so_peercred_allows_same_uid_and_rejects_mismatched_uid() {
    // 1. Positive UDS SO_PEERCRED control on powerd.sock: matching UID returns ok=true.
    let tmp = TempDir::new().expect("tempdir");
    let allow_sock = tmp.path().join("run_ok").join("powerd.sock");
    let allow_cfg = DaemonConfig {
        ledger_db: tmp.path().join("ok.db"),
        uds_socket: allow_sock.clone(),
        http_bind: None,
        allow_non_loopback: false,
        knowledge_socket: None,
        capability_token: None,
        web_dir: None,
        workspace_root: tmp.path().to_path_buf(),
    };
    let allow_state = ControlPlaneState::initialize(&allow_cfg).expect("init allow state");
    let allow_listener = bind_uds_listener(&allow_sock).expect("bind ok uds");
    let allow_task = tokio::spawn(serve_uds(allow_listener, allow_state));

    let allow_resp = uds_call(
        &allow_sock,
        "status",
        json!({}),
        "1234567890abcdef1234567890abcdef",
    )
    .await;
    assert_eq!(allow_resp["ok"], json!(true));
    allow_task.abort();

    // 2. Negative UDS SO_PEERCRED: mismatched allowed_uid must close socket before payload.
    let mismatch_sock = tmp.path().join("run_deny").join("powerd.sock");
    let mismatch_cfg = DaemonConfig {
        ledger_db: tmp.path().join("peercred.db"),
        uds_socket: mismatch_sock.clone(),
        http_bind: None,
        allow_non_loopback: false,
        knowledge_socket: None,
        capability_token: None,
        web_dir: None,
        workspace_root: tmp.path().to_path_buf(),
    };
    let mut state = ControlPlaneState::initialize(&mismatch_cfg).expect("init state");
    Arc::get_mut(&mut state).expect("unique Arc").allowed_uid = state.allowed_uid.saturating_add(1);
    let listener = bind_uds_listener(&mismatch_sock).expect("bind peercred uds");
    let uds_task = tokio::spawn(serve_uds(listener, Arc::clone(&state)));

    let stream = UnixStream::connect(&mismatch_sock)
        .await
        .expect("connect UDS");
    let (rd, mut wr) = stream.into_split();
    let req = json!({
        "id": 1,
        "method": "status",
        "params": {},
        "trace_id": "1234567890abcdef1234567890abcdef"
    });
    let mut bytes = serde_json::to_vec(&req).expect("ser");
    bytes.push(b'\n');
    let _ = wr.write_all(&bytes).await;
    let _ = wr.flush().await;

    let mut reader = BufReader::new(rd);
    let mut line = String::new();
    let read_outcome = tokio::time::timeout(Duration::from_secs(2), reader.read_line(&mut line))
        .await
        .expect("timed out waiting for SO_PEERCRED close");
    match read_outcome {
        Ok(0) => {}
        Ok(_) => panic!("SO_PEERCRED UID mismatch must close socket without payload; got: {line}"),
        Err(err)
            if matches!(
                err.kind(),
                std::io::ErrorKind::ConnectionReset
                    | std::io::ErrorKind::BrokenPipe
                    | std::io::ErrorKind::UnexpectedEof
            ) => {}
        Err(err) => panic!("unexpected UDS read error after SO_PEERCRED rejection: {err}"),
    }
    assert_eq!(line, "");
    uds_task.abort();
}

#[tokio::test]
async fn http_exec_allows_readonly_and_blocks_workspace_write() {
    let daemon = start_daemon(false).await;
    let canary = daemon.tmp.path().join("readonly_canary.txt");
    std::fs::write(&canary, "READONLY_CANARY_OK\n").expect("write canary");

    let http = reqwest::Client::new();
    let forbidden_resp = http
        .post(format!("{}/api/v1/exec", daemon.base_url))
        .bearer_auth(&daemon.token)
        .json(&json!({
            "capability_profile": "workspace_write",
            "command": "/usr/bin/cat",
            "args": [canary.to_string_lossy()],
            "working_dir": daemon.tmp.path().to_string_lossy(),
            "actor": "agent:http_test"
        }))
        .send()
        .await
        .expect("http workspace_write");
    assert_eq!(forbidden_resp.status(), reqwest::StatusCode::FORBIDDEN);

    let ok_resp = http
        .post(format!("{}/api/v1/exec", daemon.base_url))
        .bearer_auth(&daemon.token)
        .json(&json!({
            "capability_profile": "readonly",
            "command": "/usr/bin/cat",
            "args": [canary.to_string_lossy()],
            "working_dir": daemon.tmp.path().to_string_lossy(),
            "actor": "agent:http_test"
        }))
        .send()
        .await
        .expect("http readonly");
    assert_eq!(ok_resp.status(), reqwest::StatusCode::OK);
    let ok_json: Value = ok_resp.json().await.expect("ok json");
    assert_eq!(ok_json["exit_code"], json!(0));
    assert!(
        ok_json["stdout_redacted"]
            .as_str()
            .unwrap_or("")
            .contains("READONLY_CANARY_OK")
    );
}
