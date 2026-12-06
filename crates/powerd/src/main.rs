//! `powerd` single-writer control-plane daemon entrypoint.
#![forbid(unsafe_code)]

use std::path::PathBuf;

use clap::Parser;
use powerd::http_server::{bind_http_listener, build_http_router};
use powerd::service::{ControlPlaneState, DaemonConfig};
use powerd::uds_server::{bind_uds_listener, serve_uds};
use tracing_subscriber::EnvFilter;

#[derive(Debug, Parser)]
#[command(
    name = "powerd",
    version,
    about = "POWER single-writer control-plane daemon"
)]
struct Args {
    /// Path to canonical SQLite WAL ledger (`ledger.db`).
    #[arg(long, default_value = "ledger.db")]
    ledger_db: PathBuf,
    /// Path to the daemon Unix Domain Socket (`0600`).
    #[arg(long)]
    socket: PathBuf,
    /// Optional loopback HTTP/WebSocket/MCP bind address (e.g. `127.0.0.1:8787`).
    #[arg(long)]
    http_bind: Option<String>,
    /// Explicitly permit binding HTTP outside loopback (not recommended).
    #[arg(long, default_value_t = false)]
    allow_non_loopback: bool,
    /// Optional Unix Domain Socket path of the Python `power-knowledge` sidecar.
    #[arg(long)]
    knowledge_socket: Option<PathBuf>,
    /// Optional capability bearer token required for HTTP `/mcp`, `/api/v1/*`, and `/ws/events`.
    #[arg(long)]
    capability_token: Option<String>,
    /// Optional static Web cockpit directory served on HTTP fallback.
    #[arg(long)]
    web_dir: Option<PathBuf>,
    /// Workspace/vault root allowed for read-only/workspace-write broker capability profiles.
    #[arg(long, default_value = ".")]
    workspace_root: PathBuf,
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    tracing_subscriber::fmt()
        .with_env_filter(EnvFilter::from_default_env())
        .json()
        .init();

    let args = Args::parse();
    let cfg = DaemonConfig {
        ledger_db: args.ledger_db,
        uds_socket: args.socket.clone(),
        http_bind: args.http_bind,
        allow_non_loopback: args.allow_non_loopback,
        knowledge_socket: args.knowledge_socket,
        capability_token: args
            .capability_token
            .or_else(|| std::env::var("POWERD_CAPABILITY_TOKEN").ok()),
        web_dir: args.web_dir,
        workspace_root: args.workspace_root,
    };

    let state = ControlPlaneState::initialize(&cfg)?;
    let uds_listener = bind_uds_listener(&cfg.uds_socket)?;
    tracing::info!(socket = %cfg.uds_socket.display(), "powerd UDS listener bound");

    let uds_state = std::sync::Arc::clone(&state);
    let uds_task = tokio::spawn(async move {
        serve_uds(uds_listener, uds_state).await;
    });

    if let Some(ref bind_addr) = cfg.http_bind {
        let tcp = bind_http_listener(bind_addr, cfg.allow_non_loopback).await?;
        let local_addr = tcp.local_addr()?;
        tracing::info!(%local_addr, "powerd HTTP/MCP/WS listener bound");
        let router = build_http_router(std::sync::Arc::clone(&state), cfg.web_dir.clone());
        axum::serve(tcp, router)
            .with_graceful_shutdown(shutdown_signal())
            .await?;
    } else {
        shutdown_signal().await;
    }

    uds_task.abort();
    let _ = std::fs::remove_file(&cfg.uds_socket);
    Ok(())
}

async fn shutdown_signal() {
    #[cfg(unix)]
    {
        let mut term = tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
            .expect("install SIGTERM handler");
        tokio::select! {
            _ = tokio::signal::ctrl_c() => {}
            _ = term.recv() => {}
        }
    }
    #[cfg(not(unix))]
    {
        let _ = tokio::signal::ctrl_c().await;
    }
}
