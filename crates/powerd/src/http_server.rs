//! Loopback HTTP + WebSocket + MCP `2026-07-28` Streamable HTTP server for `powerd`.

use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::Arc;

use axum::extract::ws::{Message, WebSocket, WebSocketUpgrade};
use axum::extract::{Path, Query, State};
use axum::http::{HeaderMap, HeaderValue, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use power_mcp::{
    JsonRpcRequest, McpDispatcher, McpSecurityError, validate_origin, validate_protocol_headers,
    verify_capability_token,
};
use serde::Deserialize;
use serde_json::{Value, json};
use tower_http::services::ServeDir;

use crate::service::{
    ApiAppendRequest, ApiExecRequest, ApiSearchRequest, ControlPlaneState, PowerdMcpBackend,
    extract_or_generate_trace_id,
};
use crate::{KnowledgeMethodCall, KnowledgeQueryParams, SearchMode};

#[derive(Clone)]
struct HttpAppState {
    control: Arc<ControlPlaneState>,
    mcp: Arc<McpDispatcher<PowerdMcpBackend>>,
}

#[derive(Deserialize)]
struct EventsQuery {
    #[serde(default = "default_from_seq")]
    from_sequence: u64,
}

#[derive(Deserialize, Default)]
struct WsQuery {
    #[serde(default)]
    project_id: Option<String>,
}

const fn default_from_seq() -> u64 {
    1
}

/// Bind TCP listener enforcing loopback-only by default.
pub async fn bind_http_listener(
    bind_addr: &str,
    allow_non_loopback: bool,
) -> Result<tokio::net::TcpListener, String> {
    let addr: SocketAddr = bind_addr
        .parse()
        .map_err(|e| format!("invalid http_bind address '{bind_addr}': {e}"))?;
    if !addr.ip().is_loopback() && !allow_non_loopback {
        return Err(format!(
            "refusing non-loopback HTTP bind '{bind_addr}' without --allow-non-loopback"
        ));
    }
    tokio::net::TcpListener::bind(addr)
        .await
        .map_err(|e| format!("failed to bind HTTP listener {addr}: {e}"))
}

/// Build the Axum router serving `/mcp`, `/api/v1/*`, `/ws/events`, and optional static SPA files.
pub fn build_http_router(state: Arc<ControlPlaneState>, web_dir: Option<PathBuf>) -> Router {
    let app_state = HttpAppState {
        mcp: Arc::new(state.mcp_dispatcher()),
        control: state,
    };

    let router = Router::new()
        .route("/mcp", post(handle_mcp_post).get(handle_mcp_get))
        .route("/api/v1/health", get(handle_health))
        .route("/api/v1/projects/{project_id}/state", get(handle_state))
        .route(
            "/api/v1/projects/{project_id}/events",
            get(handle_get_events).post(handle_post_event),
        )
        .route("/api/v1/exec", post(handle_exec))
        .route("/api/v1/search", post(handle_search))
        .route("/ws/events", get(handle_ws_events))
        .with_state(app_state);

    if let Some(dir) = web_dir {
        router.fallback_service(ServeDir::new(dir))
    } else {
        router
    }
}

async fn handle_mcp_get() -> Response {
    (
        StatusCode::METHOD_NOT_ALLOWED,
        Json(json!({
            "error": McpSecurityError::MethodNotAllowed.to_string()
        })),
    )
        .into_response()
}

async fn handle_mcp_post(
    State(st): State<HttpAppState>,
    headers: HeaderMap,
    Json(rpc_req): Json<JsonRpcRequest>,
) -> Response {
    if let Err(err) = check_auth_and_origin(&st.control, &headers) {
        return sec_error_response(&err);
    }
    let proto = match single_hdr(&headers, "mcp-protocol-version") {
        Ok(v) => v,
        Err(e) => return sec_error_response(&e),
    };
    let mcp_method = match single_hdr(&headers, "mcp-method") {
        Ok(v) => v,
        Err(e) => return sec_error_response(&e),
    };
    if let Err(err) = validate_protocol_headers(proto, mcp_method, &rpc_req.method) {
        return sec_error_response(&err);
    }
    let trace_id = extract_trace(&headers);
    let is_notification = rpc_req.id.is_none() && rpc_req.method.starts_with("notifications/");
    let resp = st.mcp.dispatch_pinned_protocol(rpc_req, &trace_id).await;
    if is_notification {
        let mut accepted = StatusCode::ACCEPTED.into_response();
        if let Ok(val) = HeaderValue::from_str(&trace_id) {
            accepted.headers_mut().insert("x-trace-id", val);
        }
        return accepted;
    }
    json_with_trace(StatusCode::OK, &trace_id, json!(resp))
}

async fn handle_health(State(st): State<HttpAppState>, headers: HeaderMap) -> Response {
    if let Err(err) = validate_origin_headers(&headers) {
        return sec_error_response(&err);
    }
    let trace_id = extract_trace(&headers);
    let body = st.control.system_health(&trace_id).await;
    json_with_trace(StatusCode::OK, &trace_id, body)
}

async fn handle_state(
    State(st): State<HttpAppState>,
    Path(project_id): Path<String>,
    headers: HeaderMap,
) -> Response {
    if let Err(err) = check_auth_and_origin(&st.control, &headers) {
        return sec_error_response(&err);
    }
    let trace_id = extract_trace(&headers);
    match st.control.ledger.historical_state(&project_id).await {
        Ok(proj) => json_with_trace(
            StatusCode::OK,
            &trace_id,
            json!({"trace_id": trace_id, "state": proj}),
        ),
        Err(err) => json_with_trace(
            StatusCode::BAD_REQUEST,
            &trace_id,
            json!({"error": err, "trace_id": trace_id}),
        ),
    }
}

async fn handle_get_events(
    State(st): State<HttpAppState>,
    Path(project_id): Path<String>,
    Query(q): Query<EventsQuery>,
    headers: HeaderMap,
) -> Response {
    if let Err(err) = check_auth_and_origin(&st.control, &headers) {
        return sec_error_response(&err);
    }
    let trace_id = extract_trace(&headers);
    match st.control.ledger.replay(&project_id, q.from_sequence).await {
        Ok(events) => json_with_trace(
            StatusCode::OK,
            &trace_id,
            json!({"trace_id": trace_id, "events": events}),
        ),
        Err(err) => json_with_trace(
            StatusCode::BAD_REQUEST,
            &trace_id,
            json!({"error": err, "trace_id": trace_id}),
        ),
    }
}

async fn handle_post_event(
    State(st): State<HttpAppState>,
    Path(project_id): Path<String>,
    headers: HeaderMap,
    Json(req): Json<ApiAppendRequest>,
) -> Response {
    if let Err(err) = check_auth_and_origin(&st.control, &headers) {
        return sec_error_response(&err);
    }
    let trace_id = extract_trace(&headers);
    match st.control.append_event(&project_id, req, &trace_id).await {
        Ok(ev) => json_with_trace(
            StatusCode::CREATED,
            &trace_id,
            json!({"trace_id": trace_id, "event": ev}),
        ),
        Err(err) => json_with_trace(
            StatusCode::BAD_REQUEST,
            &trace_id,
            json!({"error": err, "trace_id": trace_id}),
        ),
    }
}

async fn handle_exec(
    State(st): State<HttpAppState>,
    headers: HeaderMap,
    Json(req): Json<ApiExecRequest>,
) -> Response {
    if let Err(err) = check_auth_and_origin(&st.control, &headers) {
        return sec_error_response(&err);
    }
    let trace_id = extract_trace(&headers);
    if req.capability_profile != "readonly" {
        return json_with_trace(
            StatusCode::FORBIDDEN,
            &trace_id,
            json!({
                "error": format!(
                    "HTTP /api/v1/exec only permits 'readonly' capability_profile, got '{}'",
                    req.capability_profile
                ),
                "trace_id": trace_id
            }),
        );
    }
    match st.control.execute_brokered(req, &trace_id).await {
        Ok(res) => json_with_trace(StatusCode::OK, &trace_id, json!(res)),
        Err(err) => json_with_trace(
            StatusCode::BAD_REQUEST,
            &trace_id,
            json!({"error": err, "trace_id": trace_id}),
        ),
    }
}

async fn handle_search(
    State(st): State<HttpAppState>,
    headers: HeaderMap,
    Json(req): Json<ApiSearchRequest>,
) -> Response {
    if let Err(err) = check_auth_and_origin(&st.control, &headers) {
        return sec_error_response(&err);
    }
    let trace_id = extract_trace(&headers);
    let vault_root = match st.control.validate_vault_root(&req.vault_root) {
        Ok(p) => p.to_string_lossy().into_owned(),
        Err(err) => {
            return json_with_trace(
                StatusCode::FORBIDDEN,
                &trace_id,
                json!({"error": err, "trace_id": trace_id}),
            );
        }
    };
    let call = KnowledgeMethodCall::Query(KnowledgeQueryParams {
        vault_root,
        query: req.query,
        mode: req.mode.unwrap_or(SearchMode::Lexical),
        limit: req.limit.unwrap_or(10).clamp(1, 100),
        rerank: req.rerank.unwrap_or(false),
    });
    let out = st
        .control
        .knowledge
        .call(call, &trace_id)
        .await
        .into_json(&trace_id);
    json_with_trace(StatusCode::OK, &trace_id, out)
}

async fn handle_ws_events(
    State(st): State<HttpAppState>,
    Query(q): Query<WsQuery>,
    headers: HeaderMap,
    ws: WebSocketUpgrade,
) -> Response {
    if let Err(err) = check_auth_and_origin(&st.control, &headers) {
        return sec_error_response(&err);
    }
    let rx = st.control.subscribe_events();
    let filter_project = q.project_id;
    ws.on_upgrade(move |socket| pump_ws_events(socket, rx, filter_project))
}

async fn pump_ws_events(
    mut socket: WebSocket,
    mut rx: tokio::sync::broadcast::Receiver<power_ledger::models::ProjectEvent>,
    filter_project: Option<String>,
) {
    while let Ok(ev) = rx.recv().await {
        if let Some(ref pid) = filter_project
            && ev.project_id != *pid
        {
            continue;
        }
        let Ok(payload) = serde_json::to_string(&ev) else {
            continue;
        };
        if socket.send(Message::Text(payload.into())).await.is_err() {
            break;
        }
    }
}

fn validate_origin_headers(headers: &HeaderMap) -> Result<(), McpSecurityError> {
    let all: Vec<_> = headers.get_all("origin").iter().collect();
    if all.len() > 1 {
        return Err(McpSecurityError::ForbiddenOrigin(
            "multiple Origin headers rejected".to_owned(),
        ));
    }
    let Some(val) = all.first() else {
        return validate_origin(None);
    };
    let origin_str = val
        .to_str()
        .map_err(|_| McpSecurityError::ForbiddenOrigin("invalid non-ASCII Origin".to_owned()))?;
    validate_origin(Some(origin_str))
}

fn single_hdr<'a>(headers: &'a HeaderMap, name: &str) -> Result<Option<&'a str>, McpSecurityError> {
    let all: Vec<_> = headers.get_all(name).iter().collect();
    if all.len() > 1 {
        return Err(McpSecurityError::BadRequest(format!(
            "duplicate '{name}' header rejected"
        )));
    }
    let Some(val) = all.first() else {
        return Ok(None);
    };
    let s = val
        .to_str()
        .map_err(|_| McpSecurityError::BadRequest(format!("invalid non-ASCII '{name}' header")))?;
    Ok(Some(s))
}

fn check_auth_and_origin(
    control: &ControlPlaneState,
    headers: &HeaderMap,
) -> Result<(), McpSecurityError> {
    validate_origin_headers(headers)?;
    let auth = single_hdr(headers, "authorization")?;
    let cap = single_hdr(headers, "x-power-capability")?;
    verify_capability_token(control.capability_token.as_deref(), auth, cap)
}

fn sec_error_response(err: &McpSecurityError) -> Response {
    let status = StatusCode::from_u16(err.status_code()).unwrap_or(StatusCode::BAD_REQUEST);
    (status, Json(json!({"error": err.to_string()}))).into_response()
}

fn hdr<'a>(headers: &'a HeaderMap, name: &str) -> Option<&'a str> {
    headers.get(name).and_then(|v| v.to_str().ok())
}

fn extract_trace(headers: &HeaderMap) -> String {
    extract_or_generate_trace_id(hdr(headers, "traceparent"), hdr(headers, "x-trace-id"))
}

fn json_with_trace(status: StatusCode, trace_id: &str, body: Value) -> Response {
    let mut resp = (status, Json(body)).into_response();
    if let Ok(val) = HeaderValue::from_str(trace_id) {
        resp.headers_mut().insert("x-trace-id", val);
    }
    resp
}
