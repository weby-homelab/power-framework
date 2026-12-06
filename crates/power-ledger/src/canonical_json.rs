//! POWER Canonical JSON v1 serializer and SHA-256 hashing.
//!
//! Guarantees byte-exact parity with `power_framework.core.canonical_json`:
//! - Recursively sorted object keys (`sort_keys=True`)
//! - UTF-8 without BOM, `ensure_ascii=False` (raw UTF-8 preserved)
//! - Compact separators `(",", ":")`
//! - Non-finite floats (`NaN`, `+inf`, `-inf`) rejected fail-closed
//! - `Option::None` envelope fields serialized explicitly as `null`

use std::collections::BTreeMap;

use serde_json::{Map, Number, Value};
use sha2::{Digest, Sha256};

use crate::models::{LedgerError, ProjectEvent};

/// Format an `f64` identically to Python's `json.dumps(..., allow_nan=False)` (`repr(float)`).
pub fn format_python_float(value: f64) -> Result<String, LedgerError> {
    if !value.is_finite() {
        return Err(LedgerError::NonFiniteFloat);
    }
    if value == 0.0 {
        return Ok(if value.is_sign_negative() {
            "-0.0".to_owned()
        } else {
            "0.0".to_owned()
        });
    }

    // `serde_json::to_string(&f64)` uses `ryu` for shortest round-trip decimal digits.
    let raw = serde_json::to_string(&value).map_err(|_| LedgerError::NonFiniteFloat)?;
    let (neg, body) = match raw.strip_prefix('-') {
        Some(rest) => (true, rest),
        None => (false, raw.as_str()),
    };

    // Parse ryu output into (mantissa_digits_trimmed, decimal_exp_of_first_digit).
    let (sig_part, exp_part) = match body.split_once(['e', 'E']) {
        Some((m, e)) => (m, e.parse::<i32>().unwrap_or(0)),
        None => (body, 0),
    };
    let mut digits = String::with_capacity(sig_part.len());
    let mut dot_offset: Option<usize> = None;
    for ch in sig_part.chars() {
        if ch == '.' {
            dot_offset = Some(digits.len());
        } else {
            digits.push(ch);
        }
    }
    let frac_len = dot_offset.map_or(0, |pos| digits.len().saturating_sub(pos));
    let raw_exp = exp_part - i32::try_from(frac_len).unwrap_or(0);

    // Strip leading zeros and compute exponent of most-significant digit.
    let first_nz = digits.find(|c| c != '0').unwrap_or(digits.len());
    let trimmed_leading = &digits[first_nz..];
    let trimmed = trimmed_leading.trim_end_matches('0');
    let trailing_zeros = trimmed_leading.len() - trimmed.len();
    let total_digits = trimmed.len();
    // value = (trimmed integer) * 10^(raw_exp + trailing_zeros)
    let p10 = raw_exp + i32::try_from(trailing_zeros).unwrap_or(0);
    // Scientific exponent where 1 <= m < 10: msd_exp = p10 + total_digits - 1
    let msd_exp = p10 + i32::try_from(total_digits).unwrap_or(0) - 1;

    let mut out = String::new();
    if neg {
        out.push('-');
    }

    // Python CPython `PyOS_double_to_string` ('r' format) switches to `e` notation
    // when msd_exp < -4 or msd_exp >= 16.
    if !(-4..16).contains(&msd_exp) {
        let mut chars = trimmed.chars();
        if let Some(first) = chars.next() {
            out.push(first);
            let rest: String = chars.collect();
            if !rest.is_empty() {
                out.push('.');
                out.push_str(&rest);
            }
        }
        out.push('e');
        {
            use std::fmt::Write as _;
            if msd_exp >= 0 {
                out.push('+');
                let _ = write!(out, "{msd_exp:02}");
            } else {
                out.push('-');
                let _ = write!(out, "{:02}", msd_exp.unsigned_abs());
            }
        }
    } else if p10 >= 0 {
        out.push_str(trimmed);
        for _ in 0..p10 {
            out.push('0');
        }
        out.push_str(".0");
    } else {
        let shift = usize::try_from(-p10).unwrap_or(0);
        if shift >= total_digits {
            out.push_str("0.");
            for _ in 0..(shift - total_digits) {
                out.push('0');
            }
            out.push_str(trimmed);
        } else {
            let split = total_digits - shift;
            out.push_str(&trimmed[..split]);
            out.push('.');
            out.push_str(&trimmed[split..]);
        }
    }

    Ok(out)
}

fn write_canonical_string(s: &str, out: &mut String) {
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\u{0008}' => out.push_str("\\b"),
            '\u{000c}' => out.push_str("\\f"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => {
                use std::fmt::Write as _;
                let _ = write!(out, "\\u{:04x}", c as u32);
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

fn write_canonical_number(n: &Number, out: &mut String) -> Result<(), LedgerError> {
    if let Some(i) = n.as_i64() {
        use std::fmt::Write as _;
        let _ = write!(out, "{i}");
        return Ok(());
    }
    if let Some(u) = n.as_u64() {
        use std::fmt::Write as _;
        let _ = write!(out, "{u}");
        return Ok(());
    }
    if let Some(f) = n.as_f64() {
        let formatted = format_python_float(f)?;
        out.push_str(&formatted);
        return Ok(());
    }
    Err(LedgerError::NonFiniteFloat)
}

fn write_canonical_value(val: &Value, out: &mut String) -> Result<(), LedgerError> {
    match val {
        Value::Null => out.push_str("null"),
        Value::Bool(true) => out.push_str("true"),
        Value::Bool(false) => out.push_str("false"),
        Value::Number(n) => write_canonical_number(n, out)?,
        Value::String(s) => write_canonical_string(s, out),
        Value::Array(items) => {
            out.push('[');
            for (idx, item) in items.iter().enumerate() {
                if idx > 0 {
                    out.push(',');
                }
                write_canonical_value(item, out)?;
            }
            out.push(']');
        }
        Value::Object(map) => {
            let sorted: BTreeMap<&str, &Value> = map.iter().map(|(k, v)| (k.as_str(), v)).collect();
            out.push('{');
            for (idx, (k, v)) in sorted.into_iter().enumerate() {
                if idx > 0 {
                    out.push(',');
                }
                write_canonical_string(k, out);
                out.push(':');
                write_canonical_value(v, out)?;
            }
            out.push('}');
        }
    }
    Ok(())
}

/// Serialize a `serde_json::Value` into POWER Canonical JSON v1.
pub fn canonical_json_dumps(value: &Value) -> Result<String, LedgerError> {
    let mut out = String::new();
    write_canonical_value(value, &mut out)?;
    Ok(out)
}

/// Serialize a `serde_json::Value` into UTF-8 bytes without BOM.
pub fn canonical_json_bytes(value: &Value) -> Result<Vec<u8>, LedgerError> {
    Ok(canonical_json_dumps(value)?.into_bytes())
}

/// Compute lowercase hex SHA-256 digest of arbitrary byte slice.
#[must_use]
pub fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    hex::encode(hasher.finalize())
}

/// Compute SHA-256 hex digest of canonical JSON encoded event payload.
pub fn compute_payload_digest(payload: &Map<String, Value>) -> Result<String, LedgerError> {
    let value = Value::Object(payload.clone());
    let bytes = canonical_json_bytes(&value)?;
    Ok(sha256_hex(&bytes))
}

/// Compute full envelope SHA-256 digest excluding only `event_hash`.
pub fn compute_event_hash(event: &ProjectEvent) -> Result<String, LedgerError> {
    let mut value =
        serde_json::to_value(event).map_err(|e| LedgerError::Serialization(e.to_string()))?;
    if let Value::Object(ref mut map) = value {
        map.remove("event_hash");
    }
    let bytes = canonical_json_bytes(&value)?;
    Ok(sha256_hex(&bytes))
}

/// Parameters hashed by [`compute_command_fingerprint`].
pub struct CommandFingerprintInput<'a> {
    pub actor: &'a str,
    pub event_type: &'a str,
    pub payload: &'a Map<String, Value>,
    pub artifact_refs: &'a [String],
    pub evidence_refs: &'a [String],
    pub source: Option<&'a str>,
    pub session_id: Option<&'a str>,
    pub correlation_id: Option<&'a str>,
    pub causation_id: Option<&'a str>,
}

/// Compute SHA-256 command fingerprint for idempotency checks.
pub fn compute_command_fingerprint(
    input: &CommandFingerprintInput<'_>,
) -> Result<String, LedgerError> {
    let mut sorted_artifacts = input.artifact_refs.to_vec();
    sorted_artifacts.sort();
    let mut sorted_evidence = input.evidence_refs.to_vec();
    sorted_evidence.sort();

    let mut root = Map::new();
    root.insert("actor".to_owned(), Value::String(input.actor.to_owned()));
    root.insert(
        "artifact_refs".to_owned(),
        Value::Array(sorted_artifacts.into_iter().map(Value::String).collect()),
    );
    root.insert(
        "causation_id".to_owned(),
        Value::String(input.causation_id.unwrap_or("").to_owned()),
    );
    root.insert(
        "correlation_id".to_owned(),
        Value::String(input.correlation_id.unwrap_or("").to_owned()),
    );
    root.insert(
        "event_type".to_owned(),
        Value::String(input.event_type.to_owned()),
    );
    root.insert(
        "evidence_refs".to_owned(),
        Value::Array(sorted_evidence.into_iter().map(Value::String).collect()),
    );
    root.insert("payload".to_owned(), Value::Object(input.payload.clone()));
    root.insert(
        "session_id".to_owned(),
        Value::String(input.session_id.unwrap_or("").to_owned()),
    );
    root.insert(
        "source".to_owned(),
        Value::String(input.source.unwrap_or("").to_owned()),
    );

    let bytes = canonical_json_bytes(&Value::Object(root))?;
    Ok(sha256_hex(&bytes))
}

/// Generate a deterministic, regex-safe event ID from `project_id` and `idempotency_key`.
#[must_use]
pub fn generate_deterministic_event_id(project_id: &str, idempotency_key: &str) -> String {
    let digest = sha256_hex(format!("{project_id}:{idempotency_key}").as_bytes());
    format!("evt_{}", &digest[..24])
}
