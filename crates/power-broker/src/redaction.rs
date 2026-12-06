//! Secret redaction engine and process environment scrubber for `power-broker`.

use std::collections::BTreeSet;
use std::sync::LazyLock;

use regex::Regex;

const REDACTED_MARKER: &str = "[REDACTED]";

static SECRET_PATTERNS: LazyLock<Vec<Regex>> = LazyLock::new(|| {
    vec![
        Regex::new(
            r#"(?i)\b(authorization\s*:\s*bearer\s+)(?:"[^"]+"|'[^']+'|[^\s"']+)"#,
        )
        .expect("valid auth bearer regex"),
        Regex::new(
            r#"(?i)\b(bearer\s+)(?:"[A-Za-z0-9._~+/=-]{8,}"|'[A-Za-z0-9._~+/=-]{8,}'|[A-Za-z0-9._~+/=-]{8,})"#,
        )
        .expect("valid bearer regex"),
        Regex::new(
            r"\b(?:(?:sk|xox[baprs])-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{16,}|AKIA[0-9A-Z]{16})\b",
        )
        .expect("valid token regex"),
        Regex::new(
            r#"(?i)\b([A-Z0-9_]*(?:TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|PRIVATE_KEY|CREDENTIAL)[A-Z0-9_]*\s*=\s*)(?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[^\s"']+)"#,
        )
        .expect("valid kv secret regex"),
        Regex::new(
            r#"(?i)("(?:[^"]*(?:TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|PRIVATE_KEY|CREDENTIAL|AUTHORIZATION)[^"]*)"\s*:\s*")((?:[^"\\]|\\.)*)(")"#,
        )
        .expect("valid json secret regex"),
        Regex::new(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
        )
        .expect("valid pem regex"),
    ]
});

const SENSITIVE_KEY_MARKERS: &[&str] = &[
    "TOKEN",
    "SECRET",
    "PASSWORD",
    "PASSWD",
    "API_KEY",
    "PRIVATE_KEY",
    "AUTHORIZATION",
    "CREDENTIAL",
    "COOKIE",
    "SESSION_KEY",
];

const SENSITIVE_ENV_PREFIXES: &[&str] = &[
    "AWS_",
    "OPENAI_",
    "ANTHROPIC_",
    "GEMINI_",
    "GOOGLE_API_",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "HF_TOKEN",
    "HUGGING_FACE_HUB_TOKEN",
    "POWER_CAPABILITY",
];

/// Return `true` when an environment variable or field key appears secret-bearing.
#[must_use]
pub fn is_sensitive_key(name: &str) -> bool {
    let upper = name.to_ascii_uppercase();
    SENSITIVE_ENV_PREFIXES
        .iter()
        .any(|prefix| upper.starts_with(prefix))
        || SENSITIVE_KEY_MARKERS
            .iter()
            .any(|marker| upper.contains(marker))
}

/// Collect values of sensitive environment variables currently present in the parent process
/// so they can be redacted if ever echoed through another channel.
#[must_use]
pub fn collect_parent_sensitive_values() -> Vec<String> {
    let mut values = BTreeSet::new();
    for (k_os, v_os) in std::env::vars_os() {
        let k = k_os.to_string_lossy();
        let v = v_os.to_string_lossy();
        if is_sensitive_key(&k) && v.len() >= 6 {
            values.insert(v.into_owned());
        }
    }
    values.into_iter().collect()
}

/// Scrub secrets from `text`, returning the redacted string and replacement count.
#[must_use]
pub fn redact_text(text: &str, extra_secrets: &[String]) -> (String, u64) {
    let mut out = text.to_owned();
    let mut count: u64 = 0;

    for literal in extra_secrets {
        if literal.len() >= 4 && out.contains(literal.as_str()) {
            let matches = u64::try_from(out.matches(literal.as_str()).count()).unwrap_or(1);
            count += matches;
            out = out.replace(literal.as_str(), REDACTED_MARKER);
        }
    }

    for (idx, pat) in SECRET_PATTERNS.iter().enumerate() {
        let hits = u64::try_from(pat.find_iter(&out).count()).unwrap_or(0);
        if hits == 0 {
            continue;
        }
        count += hits;
        let replacement = match idx {
            0 | 1 | 3 => "${1}[REDACTED]",
            4 => "${1}[REDACTED]${3}",
            _ => REDACTED_MARKER,
        };
        out = pat.replace_all(&out, replacement).into_owned();
    }

    (out, count)
}
