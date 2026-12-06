//! Fail-closed capability policy validator for `power-broker`.

use std::collections::BTreeMap;
use std::fs;
use std::path::{Component, Path, PathBuf};

use crate::{
    BrokerCapabilityProfile, BrokerError, BrokerExecRequest, NetworkPolicy,
    ssrf::validate_url_syntax_and_literal,
};

/// Canonicalized, validated execution plan ready for Linux sandbox launch.
#[derive(Debug, Clone)]
pub struct ValidatedExecutionPlan {
    pub profile: BrokerCapabilityProfile,
    pub canonical_command: PathBuf,
    pub canonical_working_dir: PathBuf,
    pub allowed_read_roots: Vec<PathBuf>,
    pub allowed_write_roots: Vec<PathBuf>,
}

/// Registry of capability profiles governing brokered execution requests.
#[derive(Debug, Clone, Default)]
pub struct PolicyRegistry {
    profiles: BTreeMap<String, BrokerCapabilityProfile>,
}

impl PolicyRegistry {
    /// Create an empty registry.
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    /// Register or replace a capability profile.
    pub fn register(&mut self, profile: BrokerCapabilityProfile) {
        self.profiles.insert(profile.profile_id.clone(), profile);
    }

    /// Retrieve a capability profile by identifier.
    #[must_use]
    pub fn get(&self, profile_id: &str) -> Option<&BrokerCapabilityProfile> {
        self.profiles.get(profile_id)
    }

    /// Validate `req` fail-closed against its declared `BrokerCapabilityProfile`.
    pub fn validate_request(
        &self,
        req: &BrokerExecRequest,
    ) -> Result<ValidatedExecutionPlan, BrokerError> {
        validate_basic_fields(req)?;
        let profile = self.profiles.get(&req.capability_profile).ok_or_else(|| {
            BrokerError::PolicyDenied(format!(
                "Unknown capability profile '{}'",
                req.capability_profile
            ))
        })?;

        validate_limits(req, profile)?;
        validate_network_request(req, profile)?;
        validate_profile_paths(profile)?;

        let allowed_read_roots = canonicalize_roots(&profile.allowed_read_roots)?;
        let allowed_write_roots = canonicalize_roots(&profile.allowed_write_roots)?;
        let canonical_command = canonicalize_allowed_command(&req.command, profile)?;
        let canonical_working_dir =
            canonicalize_working_dir(&req.working_dir, &allowed_read_roots, &allowed_write_roots)?;

        Ok(ValidatedExecutionPlan {
            profile: profile.clone(),
            canonical_command,
            canonical_working_dir,
            allowed_read_roots,
            allowed_write_roots,
        })
    }
}

fn validate_basic_fields(req: &BrokerExecRequest) -> Result<(), BrokerError> {
    if req.request_id.trim().is_empty() || req.request_id.len() > 128 {
        return Err(BrokerError::PolicyDenied(
            "request_id must be 1..=128 characters".to_owned(),
        ));
    }
    if req.actor.trim().is_empty() || req.actor.len() > 128 {
        return Err(BrokerError::PolicyDenied(
            "actor must be 1..=128 characters".to_owned(),
        ));
    }
    if req.trace_id.len() != 32
        || !req
            .trace_id
            .bytes()
            .all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
    {
        return Err(BrokerError::PolicyDenied(
            "trace_id must be 32 lowercase hex digits".to_owned(),
        ));
    }
    Ok(())
}

fn validate_limits(
    req: &BrokerExecRequest,
    profile: &BrokerCapabilityProfile,
) -> Result<(), BrokerError> {
    if !(100..=600_000).contains(&req.timeout_ms) || req.timeout_ms > profile.max_timeout_ms {
        return Err(BrokerError::PolicyDenied(format!(
            "timeout_ms {} exceeds profile limit {}",
            req.timeout_ms, profile.max_timeout_ms
        )));
    }
    if req.max_memory_bytes < 1_048_576 || req.max_memory_bytes > profile.max_memory_bytes {
        return Err(BrokerError::PolicyDenied(format!(
            "max_memory_bytes {} exceeds profile limit {}",
            req.max_memory_bytes, profile.max_memory_bytes
        )));
    }
    if req.max_pids == 0 || req.max_pids > 4096 || req.max_pids > profile.max_pids {
        return Err(BrokerError::PolicyDenied(format!(
            "max_pids {} exceeds profile limit {}",
            req.max_pids, profile.max_pids
        )));
    }
    Ok(())
}

fn validate_network_request(
    req: &BrokerExecRequest,
    profile: &BrokerCapabilityProfile,
) -> Result<(), BrokerError> {
    if profile.network_policy == NetworkPolicy::Deny {
        if req.network_policy != NetworkPolicy::Deny || !req.allowed_hosts.is_empty() {
            return Err(BrokerError::PolicyDenied(
                "Profile denies outbound network access".to_owned(),
            ));
        }
        return Ok(());
    }

    for host in &req.allowed_hosts {
        let probe = format!("https://{host}/");
        validate_url_syntax_and_literal(&probe, &profile.allowed_hosts, true)?;
    }
    Ok(())
}

fn validate_profile_paths(profile: &BrokerCapabilityProfile) -> Result<(), BrokerError> {
    for p in profile
        .allowed_commands
        .iter()
        .chain(profile.allowed_read_roots.iter())
        .chain(profile.allowed_write_roots.iter())
    {
        let path = Path::new(p);
        if p.trim().is_empty() || !path.is_absolute() || has_parent_traversal(path) {
            return Err(BrokerError::PolicyDenied(format!(
                "Profile '{}' contains non-canonical/relative path '{p}'",
                profile.profile_id
            )));
        }
    }
    Ok(())
}

fn canonicalize_roots(raw_roots: &[String]) -> Result<Vec<PathBuf>, BrokerError> {
    raw_roots
        .iter()
        .map(|p| {
            fs::canonicalize(p).map_err(|_| {
                BrokerError::PolicyDenied(format!("Allowed root path does not exist: '{p}'"))
            })
        })
        .collect()
}

fn has_parent_traversal(path: &Path) -> bool {
    path.components().any(|c| matches!(c, Component::ParentDir))
}

fn canonicalize_allowed_command(
    raw_command: &str,
    profile: &BrokerCapabilityProfile,
) -> Result<PathBuf, BrokerError> {
    if raw_command.trim().is_empty() || raw_command.len() > 512 {
        return Err(BrokerError::PolicyDenied(
            "command must be 1..=512 characters".to_owned(),
        ));
    }
    let req_path = Path::new(raw_command);
    if !req_path.is_absolute() || has_parent_traversal(req_path) {
        return Err(BrokerError::PolicyDenied(format!(
            "Command path must be clean and absolute: '{raw_command}'"
        )));
    }
    let canon = fs::canonicalize(req_path).map_err(|_| {
        BrokerError::PolicyDenied(format!("Executable does not exist: '{raw_command}'"))
    })?;
    if !canon.is_file() {
        return Err(BrokerError::PolicyDenied(format!(
            "Command is not a regular file: '{raw_command}'"
        )));
    }

    let allowed = profile.allowed_commands.iter().any(|allowed_raw| {
        if allowed_raw == raw_command {
            return true;
        }
        fs::canonicalize(allowed_raw).is_ok_and(|c| c == canon)
    });
    if !allowed {
        return Err(BrokerError::PolicyDenied(format!(
            "Command '{raw_command}' is not in capability allowed_commands"
        )));
    }
    Ok(canon)
}

fn canonicalize_working_dir(
    raw_dir: &str,
    read_roots: &[PathBuf],
    write_roots: &[PathBuf],
) -> Result<PathBuf, BrokerError> {
    let p = Path::new(raw_dir);
    if raw_dir.trim().is_empty() || !p.is_absolute() || has_parent_traversal(p) {
        return Err(BrokerError::PolicyDenied(format!(
            "working_dir must be a clean absolute path: '{raw_dir}'"
        )));
    }
    let canon = fs::canonicalize(p).map_err(|_| {
        BrokerError::PolicyDenied(format!("working_dir does not exist: '{raw_dir}'"))
    })?;
    if !canon.is_dir() {
        return Err(BrokerError::PolicyDenied(format!(
            "working_dir is not a directory: '{raw_dir}'"
        )));
    }
    let within_allowed = read_roots
        .iter()
        .chain(write_roots.iter())
        .any(|root| canon.starts_with(root));
    if !within_allowed {
        return Err(BrokerError::PolicyDenied(format!(
            "working_dir '{}' is outside allowed capability roots",
            canon.display()
        )));
    }
    Ok(canon)
}
