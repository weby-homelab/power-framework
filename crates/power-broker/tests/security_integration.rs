//! Real Linux kernel Landlock, timeout, env-scrub, redaction, and SSRF security tests.

use std::collections::BTreeSet;
use std::fs;
use std::net::{IpAddr, Ipv4Addr};
use std::path::Path;
use std::sync::{Arc, Mutex};
use std::time::Instant;

use power_broker::policy::PolicyRegistry;
use power_broker::ssrf::{
    ValidatedRemoteUrl, is_unsafe_ip, validate_and_pin_url, validate_redirect_target,
    validate_url_syntax_and_literal,
};
use power_broker::{
    BrokerCapabilityProfile, BrokerDecision, BrokerExecRequest, BrokerExecResult, ExecutionBroker,
    NetworkPolicy, SandboxBackend,
};
use power_ledger::store::SqliteLedgerStore;
use serde_json::{Value, json};
use tempfile::TempDir;
use url::Url;

fn subschema(def_name: &str) -> jsonschema::Validator {
    let schema_str = include_str!("../../../contracts/broker_exec.schema.json");
    let mut schema_json: Value = serde_json::from_str(schema_str).expect("valid schema");
    schema_json["$ref"] = json!(format!("#/$defs/{def_name}"));
    jsonschema::validator_for(&schema_json).expect("compile subschema")
}

fn test_profile(workspace: &Path) -> BrokerCapabilityProfile {
    let ws = workspace.to_string_lossy().into_owned();
    BrokerCapabilityProfile {
        profile_id: "sandbox_test".to_owned(),
        allowed_commands: vec![
            "/bin/sh".to_owned(),
            "/usr/bin/cat".to_owned(),
            "/usr/bin/env".to_owned(),
            "/bin/sleep".to_owned(),
            "/usr/bin/sleep".to_owned(),
        ],
        allowed_read_roots: vec![ws.clone()],
        allowed_write_roots: vec![ws],
        network_policy: NetworkPolicy::Deny,
        allowed_hosts: Vec::new(),
        max_timeout_ms: 10_000,
        max_memory_bytes: 128 * 1024 * 1024,
        max_pids: 32,
    }
}

fn make_request(
    request_id: &str,
    workspace: &Path,
    command: &str,
    args: Vec<&str>,
    timeout_ms: u64,
) -> BrokerExecRequest {
    BrokerExecRequest {
        request_id: request_id.to_owned(),
        actor: "agent:security_test".to_owned(),
        capability_profile: "sandbox_test".to_owned(),
        command: command.to_owned(),
        args: args.into_iter().map(ToOwned::to_owned).collect(),
        working_dir: workspace.to_string_lossy().into_owned(),
        timeout_ms,
        max_memory_bytes: 128 * 1024 * 1024,
        max_pids: 32,
        network_policy: NetworkPolicy::Deny,
        allowed_hosts: Vec::new(),
        trace_id: "0123456789abcdef0123456789abcdef".to_owned(),
    }
}

#[tokio::test]
async fn landlock_blocks_etc_shadow_and_outside_canary_while_allowing_workspace() {
    let allowed_dir = TempDir::new().expect("allowed tempdir");
    let outside_dir = TempDir::new().expect("outside tempdir");

    let inside_file = allowed_dir.path().join("inside.txt");
    fs::write(&inside_file, "inside-ok\n").expect("write inside");
    let outside_canary = outside_dir.path().join("secret_canary.txt");
    fs::write(&outside_canary, "OUTSIDE_CANARY_DATA\n").expect("write outside");

    let mut reg = PolicyRegistry::new();
    reg.register(test_profile(allowed_dir.path()));
    let ledger = Arc::new(Mutex::new(
        SqliteLedgerStore::open_in_memory().expect("mem ledger"),
    ));
    let broker = ExecutionBroker::new(reg, Arc::clone(&ledger), "prj_broker_sec");

    // 1. Inside workspace works.
    let req_inside = make_request(
        "req_inside_read",
        allowed_dir.path(),
        "/usr/bin/cat",
        vec![inside_file.to_str().expect("utf8")],
        5_000,
    );
    let outcome_inside = broker.execute(&req_inside).await.expect("execute ok");
    assert_eq!(outcome_inside.decision, BrokerDecision::Allow);
    assert_eq!(outcome_inside.exit_code, Some(0));
    assert_eq!(
        outcome_inside.sandbox_backend,
        SandboxBackend::LandlockRlimit
    );
    assert!(outcome_inside.stdout_redacted.contains("inside-ok"));
    assert!(
        subschema("BrokerExecResult")
            .is_valid(&serde_json::to_value(&outcome_inside).expect("json"))
    );

    // 2. Reading /etc/shadow is blocked inside Landlock.
    let req_shadow = make_request(
        "req_shadow",
        allowed_dir.path(),
        "/usr/bin/cat",
        vec!["/etc/shadow"],
        5_000,
    );
    let outcome_shadow = broker.execute(&req_shadow).await.expect("shadow exec");
    assert_eq!(outcome_shadow.decision, BrokerDecision::Allow);
    assert_ne!(outcome_shadow.exit_code, Some(0));
    assert!(!outcome_shadow.stdout_redacted.contains("root:"));

    // 3. Reading & writing outside canary file is blocked by Landlock.
    let req_outside_read = make_request(
        "req_outside_read",
        allowed_dir.path(),
        "/usr/bin/cat",
        vec![outside_canary.to_str().expect("utf8")],
        5_000,
    );
    let outcome_outside_read = broker
        .execute(&req_outside_read)
        .await
        .expect("outside read");
    assert_ne!(outcome_outside_read.exit_code, Some(0));
    assert!(
        !outcome_outside_read
            .stdout_redacted
            .contains("OUTSIDE_CANARY_DATA")
    );

    let write_out_target = outside_dir.path().join("escaped_write.txt");
    let write_cmd = format!("echo pwn > {}", write_out_target.display());
    let req_outside_write = make_request(
        "req_outside_write",
        allowed_dir.path(),
        "/bin/sh",
        vec!["-c", &write_cmd],
        5_000,
    );
    let outcome_outside_write = broker
        .execute(&req_outside_write)
        .await
        .expect("outside write");
    assert_ne!(outcome_outside_write.exit_code, Some(0));
    assert!(!write_out_target.exists());
}

#[tokio::test]
async fn timeout_kills_process_group_and_scrubs_parent_env_and_redacts_ledger() {
    let ws = TempDir::new().expect("ws");
    let mut reg = PolicyRegistry::new();
    reg.register(test_profile(ws.path()));
    let ledger = Arc::new(Mutex::new(
        SqliteLedgerStore::open_in_memory().expect("mem ledger"),
    ));
    let mut broker = ExecutionBroker::new(reg, Arc::clone(&ledger), "prj_broker_redact");
    broker.add_sensitive_literals(["sk-supersecret-1234567890", "my-super-secret-jwt-999"]);

    // 1. Timeout kills process group AND orphaned grandchildren holding stdout open.
    let started = Instant::now();
    let req_timeout = make_request(
        "req_timeout",
        ws.path(),
        "/bin/sh",
        vec!["-c", "sleep 30 & sleep 30"],
        250,
    );
    let outcome_timeout: BrokerExecResult =
        broker.execute(&req_timeout).await.expect("timeout exec");
    assert!(outcome_timeout.timed_out);
    assert!(outcome_timeout.exit_code.is_none());
    assert!(started.elapsed().as_secs() < 5);

    // 2. env_clear leaves only minimal safe environment variables.
    let req_env = make_request("req_env", ws.path(), "/usr/bin/env", Vec::new(), 5_000);
    let outcome_env = broker.execute(&req_env).await.expect("env exec");
    assert_eq!(outcome_env.exit_code, Some(0));
    let env_lines: Vec<&str> = outcome_env.stdout_redacted.lines().collect();
    assert!(
        env_lines.len() <= 4,
        "unexpected inherited env vars: {env_lines:?}"
    );
    assert!(env_lines.contains(&"PATH=/usr/bin:/bin"));

    // 3. Echoed secret tokens & JSON credentials are scrubbed from result AND ledger audit event.
    let req_secret = make_request(
        "req_secret_echo",
        ws.path(),
        "/bin/sh",
        vec![
            "-c",
            "printf 'SECRET_TOKEN=sk-supersecret-1234567890\\nAuthorization: Bearer my-super-secret-jwt-999\\n{\"api_key\":\"opaque_json_val_999\"}\\n'",
        ],
        5_000,
    );
    let outcome_secret = broker.execute(&req_secret).await.expect("secret exec");
    assert_eq!(outcome_secret.exit_code, Some(0));
    assert!(outcome_secret.redactions_count >= 3);
    assert!(
        !outcome_secret
            .stdout_redacted
            .contains("sk-supersecret-1234567890")
    );
    assert!(
        !outcome_secret
            .stdout_redacted
            .contains("my-super-secret-jwt-999")
    );
    assert!(
        !outcome_secret
            .stdout_redacted
            .contains("opaque_json_val_999")
    );
    assert!(outcome_secret.stdout_redacted.contains("[REDACTED]"));

    let events = ledger
        .lock()
        .expect("lock")
        .replay("prj_broker_redact", 1)
        .expect("replay");
    assert_eq!(events.len(), 3);
    for ev in &events {
        let serialized = serde_json::to_string(ev).expect("ser");
        assert!(!serialized.contains("sk-supersecret-1234567890"));
        assert!(!serialized.contains("my-super-secret-jwt-999"));
        assert!(!serialized.contains("opaque_json_val_999"));
        assert!(subschema("BrokerAuditEvent").is_valid(&Value::Object(ev.payload.clone())));
    }
}

#[tokio::test]
async fn policy_denies_relative_commands_and_traversal_and_records_audit() {
    let ws = TempDir::new().expect("ws");
    let mut reg = PolicyRegistry::new();
    reg.register(test_profile(ws.path()));
    let ledger = Arc::new(Mutex::new(
        SqliteLedgerStore::open_in_memory().expect("mem ledger"),
    ));
    let broker = ExecutionBroker::new(reg, Arc::clone(&ledger), "prj_broker_deny");

    let denied_cases = [
        ("req_rel_cmd", "cat", ws.path().to_str().expect("p")),
        (
            "req_traversal",
            "/usr/bin/../bin/cat",
            ws.path().to_str().expect("p"),
        ),
        (
            "req_unlisted_cmd",
            "/usr/bin/id",
            ws.path().to_str().expect("p"),
        ),
        ("req_outside_cwd", "/usr/bin/cat", "/etc"),
    ];

    for (rid, cmd, cwd) in denied_cases {
        let mut req = make_request(rid, ws.path(), cmd, Vec::new(), 5_000);
        cwd.clone_into(&mut req.working_dir);
        let res = broker.execute(&req).await.expect("deny result");
        assert_eq!(res.decision, BrokerDecision::Deny, "case {rid}");
        assert_eq!(res.sandbox_backend, SandboxBackend::PolicyDenied);
        assert!(subschema("BrokerExecResult").is_valid(&serde_json::to_value(&res).expect("ser")));
    }

    let mut malformed = make_request("", ws.path(), "/usr/bin/cat", Vec::new(), 5_000);
    String::new().clone_into(&mut malformed.actor);
    "BAD_TRACE".clone_into(&mut malformed.trace_id);
    let malformed_res = broker.execute(&malformed).await.expect("malformed deny");
    assert_eq!(malformed_res.decision, BrokerDecision::Deny);
    assert!(
        subschema("BrokerExecResult").is_valid(&serde_json::to_value(&malformed_res).expect("ser"))
    );

    let events = ledger
        .lock()
        .expect("lock")
        .replay("prj_broker_deny", 1)
        .expect("replay");
    assert_eq!(events.len(), 5);
    for ev in &events {
        assert!(subschema("BrokerAuditEvent").is_valid(&Value::Object(ev.payload.clone())));
    }
}

#[tokio::test]
async fn ssrf_guard_blocks_loopback_metadata_mapped_ipv6_and_redirects() {
    let denied_urls = [
        "http://127.0.0.1/admin",
        "http://[::1]:8080/health",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::ffff:127.0.0.1]/",
        "http://[64:ff9b::127.0.0.1]/",
        "http://100.64.0.1/",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://localhost:8080/mcp",
        "file:///etc/passwd",
        "https://user:secret@93.184.216.34/",
        "https://93.184.216.34/#frag",
    ];
    for u in denied_urls {
        assert!(
            validate_and_pin_url(u, &[], false).await.is_err(),
            "URL must be denied by SSRF guard: {u}"
        );
    }

    assert!(is_unsafe_ip(IpAddr::V4(Ipv4Addr::new(169, 254, 169, 254))));
    assert!(!is_unsafe_ip(IpAddr::V4(Ipv4Addr::new(93, 184, 216, 34))));

    let allowed = vec!["93.184.216.34".to_owned()];
    let pinned = validate_and_pin_url("https://93.184.216.34/v1/embeddings", &allowed, true)
        .await
        .expect("valid public pinned URL");
    assert_eq!(pinned.port, 443);
    assert_eq!(pinned.pinned_addrs.len(), 1);

    let mut visited = BTreeSet::new();
    visited.insert(pinned.url.as_str().to_owned());
    assert!(
        validate_redirect_target("https", &pinned, "http://127.0.0.1/", &[], &mut visited)
            .await
            .is_err()
    );
    assert!(
        validate_redirect_target(
            "https",
            &pinned,
            "http://93.184.216.34/downgrade",
            &allowed,
            &mut visited
        )
        .await
        .is_err()
    );
    assert!(
        validate_redirect_target(
            "https",
            &pinned,
            "https://93.184.216.34/v1/embeddings",
            &allowed,
            &mut visited
        )
        .await
        .is_err(),
        "redirect loop must be denied"
    );
    assert_eq!(pinned.scheme, "https");
    let syntax_ok: ValidatedRemoteUrl = pinned;
    assert_eq!(syntax_ok.port, 443);
    assert!(validate_url_syntax_and_literal("https://93.184.216.34/", &allowed, true).is_ok());
    assert!(
        Url::parse("https://93.184.216.34/").is_ok(),
        "url crate verified"
    );
}

#[tokio::test]
async fn landlock_denies_tcp_connect_under_network_policy_deny() {
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0")
        .await
        .expect("bind local listener");
    let port = listener.local_addr().expect("listener addr").port();
    let accept_task = tokio::spawn(async move {
        loop {
            if listener.accept().await.is_err() {
                break;
            }
        }
    });

    let ws = TempDir::new().expect("ws");
    let mut deny_profile = test_profile(ws.path());
    deny_profile
        .allowed_commands
        .push("/usr/bin/python3".to_owned());

    let mut allow_profile = deny_profile.clone();
    allow_profile.profile_id = "sandbox_net_allow".to_owned();
    allow_profile.network_policy = NetworkPolicy::Allowlist;

    let mut reg = PolicyRegistry::new();
    reg.register(deny_profile);
    reg.register(allow_profile);

    let ledger = Arc::new(Mutex::new(
        SqliteLedgerStore::open_in_memory().expect("mem ledger"),
    ));
    let broker = ExecutionBroker::new(reg, Arc::clone(&ledger), "prj_broker_net_deny");

    let py_code = format!(
        "import errno, socket, sys\ns = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\ns.settimeout(1.0)\ntry:\n    s.connect(('127.0.0.1', {port}))\n    sys.stdout.write('CONNECTED_OK\\n')\n    sys.exit(0)\nexcept PermissionError as exc:\n    sys.stderr.write(f'LANDLOCK_CONNECT_ERR:{{exc.errno == errno.EACCES}}:{{exc.errno}}\\n')\n    sys.exit(42 if exc.errno == errno.EACCES else 43)\nfinally:\n    s.close()\n"
    );

    // 1. Positive control: identical command succeeds when NetworkPolicy != Deny.
    let mut req_allow = make_request(
        "req_tcp_allow_control",
        ws.path(),
        "/usr/bin/python3",
        vec!["-c", &py_code],
        5_000,
    );
    req_allow.capability_profile = "sandbox_net_allow".to_owned();
    req_allow.network_policy = NetworkPolicy::Allowlist;
    let outcome_allow = broker.execute(&req_allow).await.expect("tcp allow control");
    assert_eq!(outcome_allow.decision, BrokerDecision::Allow);
    assert!(!outcome_allow.timed_out);
    assert_eq!(
        outcome_allow.exit_code,
        Some(0),
        "positive control connect failed: stdout={} stderr={}",
        outcome_allow.stdout_redacted,
        outcome_allow.stderr_redacted
    );
    assert!(outcome_allow.stdout_redacted.contains("CONNECTED_OK"));

    // 2. Negative enforcement: NetworkPolicy::Deny blocks socket.connect() in kernel Landlock ABI v4+ with EACCES.
    let req_deny = make_request(
        "req_tcp_deny",
        ws.path(),
        "/usr/bin/python3",
        vec!["-c", &py_code],
        5_000,
    );
    let outcome = broker.execute(&req_deny).await.expect("tcp deny exec");
    accept_task.abort();

    assert_eq!(outcome.decision, BrokerDecision::Allow);
    assert_eq!(outcome.sandbox_backend, SandboxBackend::LandlockRlimit);
    assert!(!outcome.timed_out);
    assert_eq!(
        outcome.exit_code,
        Some(42),
        "expected exit code 42 (PermissionError EACCES on connect), got stdout={} stderr={}",
        outcome.stdout_redacted,
        outcome.stderr_redacted
    );
    assert!(!outcome.stdout_redacted.contains("CONNECTED_OK"));
    assert!(
        outcome
            .stderr_redacted
            .contains("LANDLOCK_CONNECT_ERR:True:"),
        "expected EACCES on socket.connect under Landlock, got stderr: {}",
        outcome.stderr_redacted
    );

    let events = ledger
        .lock()
        .expect("lock")
        .replay("prj_broker_net_deny", 1)
        .expect("replay");
    assert_eq!(events.len(), 2);
    for ev in &events {
        assert!(subschema("BrokerAuditEvent").is_valid(&Value::Object(ev.payload.clone())));
    }
}
