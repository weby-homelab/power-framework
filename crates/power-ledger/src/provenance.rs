//! Exact-byte content-addressed provenance capture and verification (`power.provenance.v1`).

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use thiserror::Error;

use crate::canonical_json::sha256_hex;
use crate::models::validate_timestamp;

pub const PROVENANCE_SCHEMA_VERSION: &str = "power.provenance.v1";

#[derive(Debug, Error)]
pub enum ProvenanceError {
    #[error("{0}")]
    Invalid(String),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Authority {
    Unknown,
    Human,
    Publisher,
    Agent,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Freshness {
    Unknown,
    Current,
    Stale,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Support {
    Unverified,
    Supported,
    Unsupported,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Contradiction {
    None,
    Possible,
    Confirmed,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ReviewState {
    Unreviewed,
    Reviewed,
    Rejected,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ProvenanceRecord {
    pub schema_version: String,
    pub source_identity: String,
    pub content_sha256: String,
    pub captured_at: String,
    pub authority: Authority,
    pub freshness: Freshness,
    pub support: Support,
    pub contradiction: Contradiction,
    pub review_state: ReviewState,
    pub size_bytes: u64,
    pub media_type: String,
    pub egress_policy: String,
}

impl ProvenanceRecord {
    /// Validate invariants matching Python `ProvenanceRecord.__post_init__`.
    pub fn validate(&self) -> Result<(), ProvenanceError> {
        if self.schema_version != PROVENANCE_SCHEMA_VERSION {
            return Err(ProvenanceError::Invalid(
                "unsupported provenance schema".to_owned(),
            ));
        }
        if self.source_identity.trim().is_empty() {
            return Err(ProvenanceError::Invalid(
                "source_identity must be non-empty".to_owned(),
            ));
        }
        if self.content_sha256.len() != 64
            || !self
                .content_sha256
                .bytes()
                .all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
        {
            return Err(ProvenanceError::Invalid(
                "content_sha256 must be a lowercase SHA-256 digest".to_owned(),
            ));
        }
        validate_timestamp(&self.captured_at).map_err(|_| {
            ProvenanceError::Invalid("captured_at must include UTC timezone".to_owned())
        })?;
        if self.egress_policy.trim().is_empty() {
            return Err(ProvenanceError::Invalid(
                "egress_policy must be non-empty".to_owned(),
            ));
        }
        Ok(())
    }

    /// Parse from a JSON object and fail closed on unknown schema or invalid fields.
    pub fn from_json_value(value: &Value) -> Result<Self, ProvenanceError> {
        let obj: &Map<String, Value> = value.as_object().ok_or_else(|| {
            ProvenanceError::Invalid("provenance record must be an object".to_owned())
        })?;
        let schema_version = obj
            .get("schema_version")
            .and_then(Value::as_str)
            .ok_or_else(|| ProvenanceError::Invalid("unsupported provenance schema".to_owned()))?;
        if schema_version != PROVENANCE_SCHEMA_VERSION {
            return Err(ProvenanceError::Invalid(
                "unsupported provenance schema".to_owned(),
            ));
        }
        let size_val = obj
            .get("size_bytes")
            .and_then(Value::as_i64)
            .ok_or_else(|| ProvenanceError::Invalid("size_bytes must be an integer".to_owned()))?;
        if size_val < 0 {
            return Err(ProvenanceError::Invalid(
                "size_bytes must be non-negative".to_owned(),
            ));
        }

        let record: Self = serde_json::from_value(value.clone())
            .map_err(|e| ProvenanceError::Invalid(format!("malformed provenance record: {e}")))?;
        record.validate()?;
        Ok(record)
    }
}

/// Create a content-addressed provenance record from exact bytes.
pub fn capture_bytes(
    content: &[u8],
    source_identity: &str,
    media_type: &str,
    authority: Authority,
    freshness: Freshness,
    support: Support,
    captured_at: &str,
) -> Result<ProvenanceRecord, ProvenanceError> {
    let record = ProvenanceRecord {
        schema_version: PROVENANCE_SCHEMA_VERSION.to_owned(),
        source_identity: source_identity.to_owned(),
        content_sha256: sha256_hex(content),
        captured_at: captured_at.to_owned(),
        authority,
        freshness,
        support,
        contradiction: Contradiction::None,
        review_state: ReviewState::Unreviewed,
        size_bytes: u64::try_from(content.len()).unwrap_or(u64::MAX),
        media_type: media_type.to_owned(),
        egress_policy: "deny".to_owned(),
    };
    record.validate()?;
    Ok(record)
}

/// Verify exact captured bytes against a `ProvenanceRecord`.
#[must_use]
pub fn verify_bytes(record: &ProvenanceRecord, content: &[u8]) -> bool {
    if record.validate().is_err() {
        return false;
    }
    let expected_len = u64::try_from(content.len()).unwrap_or(u64::MAX);
    record.size_bytes == expected_len && record.content_sha256 == sha256_hex(content)
}
