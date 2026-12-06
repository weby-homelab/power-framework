//! Security guards for MCP `2026-07-28` Streamable HTTP:
//! strict loopback `Origin`, `MCP-Protocol-Version`, `Mcp-Method`, and constant-time capability tokens.

use sha2::{Digest as _, Sha256};
use subtle::ConstantTimeEq as _;
use url::Url;

/// Required MCP Streamable HTTP protocol revision.
pub const MCP_PROTOCOL_VERSION: &str = "2026-07-28";

/// HTTP-layer rejection produced before JSON-RPC dispatch.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum McpSecurityError {
    #[error("cross-origin browser request forbidden: {0}")]
    ForbiddenOrigin(String),
    #[error("missing or invalid capability token")]
    Unauthorized,
    #[error("invalid MCP protocol header: {0}")]
    BadRequest(String),
    #[error("legacy SSE GET transport is disabled in MCP 2026-07-28; use POST /mcp")]
    MethodNotAllowed,
}

impl McpSecurityError {
    /// Corresponding HTTP status code.
    #[must_use]
    pub const fn status_code(&self) -> u16 {
        match self {
            Self::ForbiddenOrigin(_) => 403,
            Self::Unauthorized => 401,
            Self::BadRequest(_) => 400,
            Self::MethodNotAllowed => 405,
        }
    }
}

/// Reject any non-loopback `Origin` header (`403 Forbidden`).
/// Non-browser CLI/UDS clients may omit `Origin`.
pub fn validate_origin(origin: Option<&str>) -> Result<(), McpSecurityError> {
    let Some(raw) = origin else {
        return Ok(());
    };
    let trimmed = raw.trim();
    if trimmed.is_empty() || trimmed.eq_ignore_ascii_case("null") {
        return Err(McpSecurityError::ForbiddenOrigin(
            "opaque or empty Origin header rejected".to_owned(),
        ));
    }
    let parsed = Url::parse(trimmed)
        .map_err(|_| McpSecurityError::ForbiddenOrigin(format!("malformed Origin '{trimmed}'")))?;
    if !matches!(parsed.scheme(), "http" | "https") {
        return Err(McpSecurityError::ForbiddenOrigin(format!(
            "unsupported Origin scheme '{}'",
            parsed.scheme()
        )));
    }
    if !parsed.username().is_empty() || parsed.password().is_some() || parsed.fragment().is_some() {
        return Err(McpSecurityError::ForbiddenOrigin(
            "Origin must not contain credentials or fragments".to_owned(),
        ));
    }
    if parsed.path() != "/" || parsed.query().is_some() {
        return Err(McpSecurityError::ForbiddenOrigin(
            "Origin must not contain path or query".to_owned(),
        ));
    }
    let host = parsed
        .host_str()
        .unwrap_or_default()
        .trim_start_matches('[')
        .trim_end_matches(']')
        .to_ascii_lowercase();
    if matches!(host.as_str(), "127.0.0.1" | "localhost" | "::1") {
        Ok(())
    } else {
        Err(McpSecurityError::ForbiddenOrigin(format!(
            "non-loopback Origin '{host}' rejected"
        )))
    }
}

/// Validate `MCP-Protocol-Version` (`2026-07-28`) and `Mcp-Method` header consistency.
pub fn validate_protocol_headers(
    protocol_version: Option<&str>,
    mcp_method_header: Option<&str>,
    rpc_method: &str,
) -> Result<(), McpSecurityError> {
    match protocol_version.map(str::trim) {
        Some(MCP_PROTOCOL_VERSION) => {}
        Some(other) => {
            return Err(McpSecurityError::BadRequest(format!(
                "unsupported MCP-Protocol-Version '{other}', expected '{MCP_PROTOCOL_VERSION}'"
            )));
        }
        None => {
            return Err(McpSecurityError::BadRequest(format!(
                "missing required MCP-Protocol-Version header ('{MCP_PROTOCOL_VERSION}')"
            )));
        }
    }

    if let Some(header_method) = mcp_method_header.map(str::trim)
        && header_method != rpc_method
    {
        return Err(McpSecurityError::BadRequest(format!(
            "Mcp-Method header '{header_method}' does not match JSON-RPC method '{rpc_method}'"
        )));
    }
    Ok(())
}

/// Verify bearer or `X-Power-Capability` token using constant-time byte equality.
pub fn verify_capability_token(
    expected_token: Option<&str>,
    authorization_header: Option<&str>,
    capability_header: Option<&str>,
) -> Result<(), McpSecurityError> {
    let Some(expected) = expected_token.map(str::trim).filter(|t| !t.is_empty()) else {
        return Ok(());
    };

    let candidate = capability_header
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .or_else(|| {
            authorization_header.and_then(|raw| {
                let raw = raw.trim();
                raw.strip_prefix("Bearer ")
                    .or_else(|| raw.strip_prefix("bearer "))
                    .map(str::trim)
            })
        });

    let Some(provided) = candidate else {
        return Err(McpSecurityError::Unauthorized);
    };

    if constant_time_str_eq(expected, provided) {
        Ok(())
    } else {
        Err(McpSecurityError::Unauthorized)
    }
}

fn constant_time_str_eq(a: &str, b: &str) -> bool {
    let ha = Sha256::digest(a.as_bytes());
    let hb = Sha256::digest(b.as_bytes());
    bool::from(ha.ct_eq(&hb))
}
