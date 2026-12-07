//! `power` CLI and thin synchronous `power mcp-proxy` (`<15ms` cold start, no ML runtime).
#![forbid(unsafe_code)]

use std::io::{self, BufRead as _, BufReader, Write as _};
use std::os::unix::fs::MetadataExt as _;
use std::os::unix::net::UnixStream;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use clap::{Parser, Subcommand};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

#[derive(Debug, Parser)]
#[command(name = "power", version, about = "POWER control plane CLI")]
struct Cli {
    /// Path to `powerd` Unix Domain Socket.
    #[arg(long, global = true)]
    socket: Option<PathBuf>,
    /// Emit raw machine-readable JSON.
    #[arg(long, global = true, default_value_t = false)]
    json: bool,
    /// Optional W3C `trace_id` (32 lowercase hex) to propagate across the call.
    #[arg(long, global = true)]
    trace_id: Option<String>,
    #[command(subcommand)]
    command: Commands,
}

#[derive(Debug, Subcommand)]
enum Commands {
    /// Query `powerd` + ledger + optional knowledge sidecar status.
    Status,
    /// Single-writer ledger operations (`append`, `verify`, `replay`, `state`).
    Ledger {
        #[command(subcommand)]
        action: LedgerAction,
    },
    /// Run a command inside the `power-broker` Landlock sandbox.
    Exec {
        #[arg(long, default_value = "readonly")]
        profile: String,
        #[arg(long)]
        actor: String,
        #[arg(long)]
        working_dir: Option<String>,
        #[arg(long)]
        audit_project: Option<String>,
        #[arg(required = true)]
        command: String,
        #[arg(last = true)]
        args: Vec<String>,
    },
    /// Search vault knowledge via `powerd` -> `power-knowledge` UDS.
    Search {
        #[arg(long)]
        vault: String,
        #[arg(long, default_value = "lexical")]
        mode: String,
        #[arg(long, default_value_t = 10)]
        limit: u16,
        query: String,
    },
    /// Thin stdio-to-UDS MCP 2026-07-28 proxy (<15ms startup, zero Python/ML deps).
    McpProxy,
}

#[derive(Debug, Subcommand)]
enum LedgerAction {
    Append {
        #[arg(long)]
        project: String,
        #[arg(long)]
        event_type: String,
        #[arg(long)]
        actor: String,
        #[arg(long, default_value = "{}")]
        payload: String,
        #[arg(long)]
        idempotency_key: Option<String>,
    },
    Verify {
        #[arg(long)]
        project: String,
    },
    Replay {
        #[arg(long)]
        project: String,
        #[arg(long, default_value_t = 1)]
        from_sequence: u64,
    },
    State {
        #[arg(long)]
        project: String,
    },
}

#[derive(Debug, Serialize)]
struct UdsReq<'a> {
    id: u64,
    method: &'a str,
    params: Value,
    #[serde(skip_serializing_if = "Option::is_none")]
    trace_id: Option<&'a str>,
}

#[derive(Debug, Deserialize)]
struct UdsResp {
    ok: bool,
    result: Option<Value>,
    error: Option<String>,
}

fn resolve_socket_path(explicit: Option<PathBuf>) -> Result<PathBuf, String> {
    if let Some(p) = explicit {
        return Ok(p);
    }
    if let Some(sock) = std::env::var_os("POWERD_SOCKET") {
        return Ok(PathBuf::from(sock));
    }
    if let Some(runtime) = std::env::var_os("XDG_RUNTIME_DIR") {
        return Ok(PathBuf::from(runtime).join("power").join("powerd.sock"));
    }
    Err(
        "missing socket path: pass --socket, set POWERD_SOCKET, or ensure XDG_RUNTIME_DIR is set"
            .to_owned(),
    )
}

fn connect_authenticated_uds(sock: &Path) -> Result<UnixStream, String> {
    let meta = std::fs::symlink_metadata(sock)
        .map_err(|e| format!("cannot stat socket {}: {e}", sock.display()))?;
    if meta.file_type().is_symlink() {
        return Err(format!("refusing symlink at socket {}", sock.display()));
    }
    let self_uid = std::fs::metadata("/proc/self")
        .map_err(|e| format!("failed to read /proc/self uid: {e}"))?
        .uid();
    if meta.uid() != self_uid {
        return Err(format!(
            "socket {} is owned by UID {} (expected current UID {self_uid})",
            sock.display(),
            meta.uid()
        ));
    }
    UnixStream::connect(sock).map_err(|e| format!("connect {} failed: {e}", sock.display()))
}

fn send_uds_request(
    sock: &Path,
    method: &str,
    params: Value,
    trace_id: Option<&str>,
) -> Result<Value, String> {
    let mut stream = connect_authenticated_uds(sock)?;
    let req = UdsReq {
        id: 1,
        method,
        params,
        trace_id,
    };
    let mut bytes = serde_json::to_vec(&req).map_err(|e| e.to_string())?;
    bytes.push(b'\n');
    stream.write_all(&bytes).map_err(|e| e.to_string())?;
    stream.flush().map_err(|e| e.to_string())?;

    let mut reader = BufReader::new(stream);
    let mut line = String::new();
    let n = reader.read_line(&mut line).map_err(|e| e.to_string())?;
    if n == 0 {
        return Err("powerd closed connection without responding".to_owned());
    }
    let resp: UdsResp = serde_json::from_str(line.trim()).map_err(|e| e.to_string())?;
    if !resp.ok {
        return Err(resp.error.unwrap_or_else(|| "powerd error".to_owned()));
    }
    Ok(resp.result.unwrap_or(Value::Null))
}

fn run_mcp_proxy(sock: &Path, trace_id: Option<&str>) -> Result<(), String> {
    let mut stream = connect_authenticated_uds(sock)?;
    let mut sock_reader =
        BufReader::new(stream.try_clone().map_err(|e| format!("clone UDS: {e}"))?);
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut out_lock = stdout.lock();
    let mut next_id: u64 = 1;
    let mut resp_line = String::new();

    for line_res in stdin.lock().lines() {
        let raw = line_res.map_err(|e| e.to_string())?;
        let trimmed = raw.trim();
        if trimmed.is_empty() {
            continue;
        }
        let rpc_val: Value =
            serde_json::from_str(trimmed).map_err(|e| format!("invalid MCP stdin JSON: {e}"))?;
        let is_notification = rpc_val.get("id").is_none();
        let req = UdsReq {
            id: next_id,
            method: "mcp",
            params: rpc_val,
            trace_id,
        };
        next_id += 1;
        let mut encoded = serde_json::to_vec(&req).map_err(|e| e.to_string())?;
        encoded.push(b'\n');
        stream.write_all(&encoded).map_err(|e| e.to_string())?;
        stream.flush().map_err(|e| e.to_string())?;

        resp_line.clear();
        if sock_reader
            .read_line(&mut resp_line)
            .map_err(|e| e.to_string())?
            == 0
        {
            return Err("powerd closed UDS stream".to_owned());
        }
        let resp: UdsResp = serde_json::from_str(resp_line.trim()).map_err(|e| e.to_string())?;
        if !resp.ok {
            return Err(resp.error.unwrap_or_else(|| "powerd mcp error".to_owned()));
        }
        if is_notification {
            continue;
        }
        let mcp_json = serde_json::to_string(&resp.result.unwrap_or(Value::Null))
            .map_err(|e| e.to_string())?;
        writeln!(out_lock, "{mcp_json}").map_err(|e| e.to_string())?;
        out_lock.flush().map_err(|e| e.to_string())?;
    }
    Ok(())
}

fn dispatch_cli(cli: Cli) -> Result<Value, String> {
    let sock = resolve_socket_path(cli.socket)?;
    let trace = cli.trace_id.as_deref();
    match cli.command {
        Commands::Status => send_uds_request(&sock, "status", json!({}), trace),
        Commands::Ledger { action } => match action {
            LedgerAction::Append {
                project,
                event_type,
                actor,
                payload,
                idempotency_key,
            } => {
                let parsed: Value = serde_json::from_str(&payload)
                    .map_err(|e| format!("invalid payload JSON: {e}"))?;
                send_uds_request(
                    &sock,
                    "ledger.append",
                    json!({
                        "project_id": project,
                        "event_type": event_type,
                        "actor": actor,
                        "payload": parsed,
                        "idempotency_key": idempotency_key
                    }),
                    trace,
                )
            }
            LedgerAction::Verify { project } => send_uds_request(
                &sock,
                "ledger.verify",
                json!({"project_id": project}),
                trace,
            ),
            LedgerAction::Replay {
                project,
                from_sequence,
            } => send_uds_request(
                &sock,
                "ledger.replay",
                json!({"project_id": project, "from_sequence": from_sequence}),
                trace,
            ),
            LedgerAction::State { project } => {
                send_uds_request(&sock, "ledger.state", json!({"project_id": project}), trace)
            }
        },
        Commands::Exec {
            profile,
            actor,
            working_dir,
            audit_project,
            command,
            args,
        } => send_uds_request(
            &sock,
            "exec",
            json!({
                "capability_profile": profile,
                "actor": actor,
                "working_dir": working_dir,
                "audit_project_id": audit_project,
                "command": command,
                "args": args
            }),
            trace,
        ),
        Commands::Search {
            vault,
            mode,
            limit,
            query,
        } => send_uds_request(
            &sock,
            "search",
            json!({
                "vault_root": vault,
                "mode": mode,
                "limit": limit,
                "query": query
            }),
            trace,
        ),
        Commands::McpProxy => unreachable!("handled prior to dispatch_cli"),
    }
}

fn main() -> ExitCode {
    let cli = Cli::parse();
    if matches!(cli.command, Commands::McpProxy) {
        let sock = match resolve_socket_path(cli.socket) {
            Ok(s) => s,
            Err(err) => {
                eprintln!("{err}");
                return ExitCode::FAILURE;
            }
        };
        return match run_mcp_proxy(&sock, cli.trace_id.as_deref()) {
            Ok(()) => ExitCode::SUCCESS,
            Err(err) => {
                eprintln!("{err}");
                ExitCode::FAILURE
            }
        };
    }

    let as_json = cli.json;
    match dispatch_cli(cli) {
        Ok(val) => {
            if as_json {
                println!("{val}");
            } else {
                println!(
                    "{}",
                    serde_json::to_string_pretty(&val).unwrap_or_else(|_| val.to_string())
                );
            }
            ExitCode::SUCCESS
        }
        Err(err) => {
            if as_json {
                println!("{}", json!({"ok": false, "error": err}));
            } else {
                eprintln!("error: {err}");
            }
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::Cli;
    use clap::CommandFactory;

    #[test]
    fn cli_command_tree_is_valid() {
        Cli::command().debug_assert();
    }
}
