//! Linux Landlock, resource-limit (`setrlimit`), env-scrubbing, and process-group sandbox.

use std::os::unix::fs::FileTypeExt as _;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::time::Duration;

use landlock::{
    ABI, Access, AccessFs, AccessNet, CompatLevel, Compatible, PathBeneath, PathFd, Ruleset,
    RulesetAttr, RulesetCreated, RulesetCreatedAttr, RulesetStatus,
};
use tokio::io::{AsyncRead, AsyncReadExt};
use tokio::process::Command;

use crate::policy::ValidatedExecutionPlan;
use crate::{BrokerError, NetworkPolicy, SandboxBackend};

const MAX_CAPTURE_BYTES: usize = 1_048_576;
const TARGET_ABI: ABI = ABI::V5;

const SYSTEM_RO_PATHS: &[&str] = &[
    "/usr",
    "/lib",
    "/lib64",
    "/bin",
    "/etc/ld.so.cache",
    "/etc/alternatives",
];

/// Optional wrapper preference for sandboxed execution.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum SandboxMode {
    #[default]
    Auto,
    LandlockRlimit,
    SystemdUserScope,
    Bubblewrap,
}

/// Raw outcome from sandboxed subprocess execution (before redaction).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SandboxOutput {
    pub exit_code: Option<i32>,
    pub timed_out: bool,
    pub stdout: String,
    pub stderr: String,
    pub backend: SandboxBackend,
}

/// Probe which optional outer isolation wrappers (`systemd-run --user`, `bwrap`) are available.
#[must_use]
pub fn detect_optional_wrappers() -> (bool, bool) {
    let has_systemd = which_executable("systemd-run").is_some();
    let has_bwrap = which_executable("bwrap").is_some();
    (has_systemd, has_bwrap)
}

fn which_executable(name: &str) -> Option<PathBuf> {
    let path_var = std::env::var_os("PATH")?;
    for dir in std::env::split_paths(&path_var) {
        let candidate = dir.join(name);
        if candidate.is_file() {
            return Some(candidate);
        }
    }
    None
}

fn add_path_rule(
    ruleset: &mut RulesetCreated,
    path: &Path,
    dir_rights: landlock::BitFlags<AccessFs>,
    file_rights: landlock::BitFlags<AccessFs>,
) -> Result<(), BrokerError> {
    let Ok(meta) = std::fs::metadata(path) else {
        return Ok(());
    };
    let rights = if meta.is_dir() {
        dir_rights
    } else if meta.is_file() || meta.file_type().is_char_device() {
        file_rights
    } else {
        return Ok(());
    };
    let fd = PathFd::new(path).map_err(|e| {
        BrokerError::Sandbox(format!(
            "Landlock PathFd failed for {}: {e}",
            path.display()
        ))
    })?;
    ruleset
        .add_rule(PathBeneath::new(fd, rights))
        .map_err(|e| {
            BrokerError::Sandbox(format!(
                "Landlock add_rule failed for {}: {e}",
                path.display()
            ))
        })?;
    Ok(())
}

fn build_landlock_ruleset(
    plan: &ValidatedExecutionPlan,
    network_policy: NetworkPolicy,
) -> Result<RulesetCreated, BrokerError> {
    let all_fs = AccessFs::from_all(TARGET_ABI);
    let ro_dir = AccessFs::from_read(TARGET_ABI);
    let readonly_file_rights = ro_dir & AccessFs::from_file(TARGET_ABI);
    let readwrite_file_rights =
        (AccessFs::ReadFile | AccessFs::WriteFile | AccessFs::Execute | AccessFs::Truncate)
            & AccessFs::from_file(TARGET_ABI);

    let mut base = Ruleset::default()
        .set_compatibility(CompatLevel::BestEffort)
        .handle_access(all_fs)
        .map_err(|e| BrokerError::Sandbox(format!("Landlock handle_access FS failed: {e}")))?;

    if network_policy == NetworkPolicy::Deny {
        base = base
            .handle_access(AccessNet::from_all(ABI::V4))
            .map_err(|e| BrokerError::Sandbox(format!("Landlock handle_access Net failed: {e}")))?;
    }

    let mut created = base
        .create()
        .map_err(|e| BrokerError::Sandbox(format!("Landlock ruleset create failed: {e}")))?;

    for sys in SYSTEM_RO_PATHS {
        add_path_rule(&mut created, Path::new(sys), ro_dir, readonly_file_rights)?;
    }
    let dev_null = Path::new("/dev/null");
    add_path_rule(
        &mut created,
        dev_null,
        readwrite_file_rights,
        readwrite_file_rights,
    )?;
    add_path_rule(
        &mut created,
        &plan.canonical_command,
        ro_dir,
        readonly_file_rights,
    )?;

    for ro_root in &plan.allowed_read_roots {
        add_path_rule(&mut created, ro_root, ro_dir, readonly_file_rights)?;
    }
    for rw_root in &plan.allowed_write_roots {
        add_path_rule(&mut created, rw_root, all_fs, readwrite_file_rights)?;
    }

    Ok(created)
}

#[allow(unsafe_code)]
fn apply_child_limits_and_landlock(
    ruleset: &mut Option<RulesetCreated>,
    max_memory_bytes: u64,
    cpu_seconds: u64,
) -> std::io::Result<()> {
    // SAFETY: Running between `fork` and `execve` inside `Command::pre_exec`.
    // Only async-signal-safe POSIX/Linux syscalls (`setsid`, `setrlimit`, and
    // `landlock::RulesetCreated::restrict_self` which invokes `prctl` +
    // `landlock_restrict_self`) are called; errors use raw `ENOSYS`/`EPERM`
    // without allocating on the child heap.
    unsafe {
        if libc::setsid() == -1 {
            return Err(std::io::Error::last_os_error());
        }

        let mem_limit = libc::rlim_t::try_from(max_memory_bytes).unwrap_or(libc::rlim_t::MAX);
        let as_rlim = libc::rlimit {
            rlim_cur: mem_limit,
            rlim_max: mem_limit,
        };
        if libc::setrlimit(libc::RLIMIT_AS, &raw const as_rlim) != 0 {
            return Err(std::io::Error::last_os_error());
        }

        let cpu_limit = libc::rlim_t::try_from(cpu_seconds.max(1)).unwrap_or(600);
        let cpu_rlim = libc::rlimit {
            rlim_cur: cpu_limit,
            rlim_max: cpu_limit,
        };
        if libc::setrlimit(libc::RLIMIT_CPU, &raw const cpu_rlim) != 0 {
            return Err(std::io::Error::last_os_error());
        }

        let nofile_rlim = libc::rlimit {
            rlim_cur: 256,
            rlim_max: 256,
        };
        let _ = libc::setrlimit(libc::RLIMIT_NOFILE, &raw const nofile_rlim);

        let fsize_rlim = libc::rlimit {
            rlim_cur: 32 * 1024 * 1024,
            rlim_max: 32 * 1024 * 1024,
        };
        let _ = libc::setrlimit(libc::RLIMIT_FSIZE, &raw const fsize_rlim);
    }

    let Some(created) = ruleset.take() else {
        return Err(std::io::Error::from_raw_os_error(libc::EINVAL));
    };
    let status = created
        .restrict_self()
        .map_err(|_| std::io::Error::from_raw_os_error(libc::EPERM))?;
    if status.ruleset == RulesetStatus::NotEnforced {
        return Err(std::io::Error::from_raw_os_error(libc::EOPNOTSUPP));
    }
    Ok(())
}

#[allow(unsafe_code)]
fn install_pre_exec(cmd: &mut Command, mut ruleset: Option<RulesetCreated>, mem: u64, cpu: u64) {
    // SAFETY: `pre_exec` executes strictly in the forked child prior to `execve`
    // and only calls async-signal-safe syscalls inside `apply_child_limits_and_landlock`.
    unsafe {
        cmd.pre_exec(move || apply_child_limits_and_landlock(&mut ruleset, mem, cpu));
    }
}

#[allow(unsafe_code)]
fn kill_process_group_pid(raw_pid: Option<u32>) {
    if let Some(pid) = raw_pid
        && let Ok(pgid) = libc::pid_t::try_from(pid)
        && pgid > 0
    {
        // SAFETY: Child created a fresh session/process group via `setsid()` before `execve`;
        // negating `pgid` targets only the sandboxed subprocess tree.
        unsafe {
            let _ = libc::kill(-pgid, libc::SIGKILL);
        }
    }
}

async fn read_capped<R: AsyncRead + Unpin>(mut reader: R) -> String {
    let mut buf = Vec::new();
    let mut chunk = [0_u8; 8192];
    loop {
        match reader.read(&mut chunk).await {
            Ok(0) | Err(_) => break,
            Ok(n) => {
                let remaining = MAX_CAPTURE_BYTES.saturating_sub(buf.len());
                if remaining == 0 {
                    break;
                }
                let take = n.min(remaining);
                buf.extend_from_slice(&chunk[..take]);
                if take < n {
                    buf.extend_from_slice(b"\n[TRUNCATED]");
                    break;
                }
            }
        }
    }
    String::from_utf8_lossy(&buf).into_owned()
}

fn resolve_wrapper_command(
    plan: &ValidatedExecutionPlan,
    args: &[String],
    max_memory_bytes: u64,
    max_pids: u32,
    network_policy: NetworkPolicy,
    mode: SandboxMode,
) -> Result<(PathBuf, Vec<String>, SandboxBackend), BrokerError> {
    let (has_systemd, has_bwrap) = detect_optional_wrappers();
    match mode {
        SandboxMode::Bubblewrap => {
            if !has_bwrap {
                return Err(BrokerError::Sandbox(
                    "Bubblewrap wrapper explicitly requested but `bwrap` binary was not found"
                        .to_owned(),
                ));
            }
            let mut bwrap_args = vec![
                "--ro-bind".to_owned(),
                "/usr".to_owned(),
                "/usr".to_owned(),
                "--symlink".to_owned(),
                "usr/lib".to_owned(),
                "/lib".to_owned(),
                "--symlink".to_owned(),
                "usr/lib64".to_owned(),
                "/lib64".to_owned(),
                "--symlink".to_owned(),
                "usr/bin".to_owned(),
                "/bin".to_owned(),
                "--proc".to_owned(),
                "/proc".to_owned(),
                "--dev".to_owned(),
                "/dev".to_owned(),
                "--die-with-parent".to_owned(),
            ];
            if network_policy == NetworkPolicy::Deny {
                bwrap_args.push("--unshare-net".to_owned());
            }
            for ro in &plan.allowed_read_roots {
                let s = ro.to_string_lossy().into_owned();
                bwrap_args.extend(["--ro-bind".to_owned(), s.clone(), s]);
            }
            for rw in &plan.allowed_write_roots {
                let s = rw.to_string_lossy().into_owned();
                bwrap_args.extend(["--bind".to_owned(), s.clone(), s]);
            }
            bwrap_args.push("--".to_owned());
            bwrap_args.push(plan.canonical_command.to_string_lossy().into_owned());
            bwrap_args.extend(args.iter().cloned());
            Ok((
                PathBuf::from("bwrap"),
                bwrap_args,
                SandboxBackend::LandlockBwrap,
            ))
        }
        SandboxMode::SystemdUserScope => {
            if !has_systemd {
                return Err(BrokerError::Sandbox(
                    "systemd-run wrapper explicitly requested but binary was not found".to_owned(),
                ));
            }
            let mut sd_args = vec![
                "--user".to_owned(),
                "--scope".to_owned(),
                "--quiet".to_owned(),
                format!("-pMemoryMax={max_memory_bytes}"),
                format!("-pTasksMax={max_pids}"),
                "--".to_owned(),
                plan.canonical_command.to_string_lossy().into_owned(),
            ];
            sd_args.extend(args.iter().cloned());
            Ok((
                PathBuf::from("systemd-run"),
                sd_args,
                SandboxBackend::LandlockSystemdRun,
            ))
        }
        SandboxMode::Auto | SandboxMode::LandlockRlimit => Ok((
            plan.canonical_command.clone(),
            args.to_vec(),
            SandboxBackend::LandlockRlimit,
        )),
    }
}

/// Execute `plan` inside a constrained Linux sandbox (Landlock + `setrlimit` + `env_clear` + timeout).
pub async fn run_sandboxed(
    plan: &ValidatedExecutionPlan,
    args: &[String],
    timeout_ms: u64,
    max_memory_bytes: u64,
    max_pids: u32,
    network_policy: NetworkPolicy,
    mode: SandboxMode,
) -> Result<SandboxOutput, BrokerError> {
    let (program, full_args, backend) =
        resolve_wrapper_command(plan, args, max_memory_bytes, max_pids, network_policy, mode)?;

    let use_host_landlock = backend != SandboxBackend::LandlockBwrap;
    let ruleset = if use_host_landlock {
        Some(build_landlock_ruleset(plan, network_policy)?)
    } else {
        None
    };
    let cpu_secs = (timeout_ms / 1000).max(1);

    let mut cmd = Command::new(&program);
    cmd.args(&full_args)
        .current_dir(&plan.canonical_working_dir)
        .env_clear()
        .env("PATH", "/usr/bin:/bin")
        .env("LANG", "C.UTF-8")
        .env("LC_ALL", "C.UTF-8")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    if let Some(rs) = ruleset {
        install_pre_exec(&mut cmd, Some(rs), max_memory_bytes, cpu_secs);
    }

    let mut child = cmd
        .spawn()
        .map_err(|e| BrokerError::Sandbox(format!("Failed to spawn sandboxed process: {e}")))?;
    let child_pid = child.id();

    let stdout_pipe = child
        .stdout
        .take()
        .ok_or_else(|| BrokerError::Sandbox("Missing stdout pipe".to_owned()))?;
    let stderr_pipe = child
        .stderr
        .take()
        .ok_or_else(|| BrokerError::Sandbox("Missing stderr pipe".to_owned()))?;

    let mut stdout_task = tokio::spawn(read_capped(stdout_pipe));
    let mut stderr_task = tokio::spawn(read_capped(stderr_pipe));

    let wait_res = tokio::time::timeout(Duration::from_millis(timeout_ms), child.wait()).await;

    let (exit_code, mut timed_out) = match wait_res {
        Ok(Ok(status)) => (status.code(), false),
        Ok(Err(e)) => {
            kill_process_group_pid(child_pid);
            return Err(BrokerError::Sandbox(format!("Child wait failed: {e}")));
        }
        Err(_) => {
            kill_process_group_pid(child_pid);
            let _ = child.start_kill();
            let _ = child.wait().await;
            (None, true)
        }
    };

    let drain_deadline = Duration::from_millis(250);
    let stdout = if let Ok(res) = tokio::time::timeout(drain_deadline, &mut stdout_task).await {
        res.unwrap_or_default()
    } else {
        timed_out = true;
        kill_process_group_pid(child_pid);
        stdout_task.abort();
        String::new()
    };
    let stderr = if let Ok(res) = tokio::time::timeout(drain_deadline, &mut stderr_task).await {
        res.unwrap_or_default()
    } else {
        timed_out = true;
        kill_process_group_pid(child_pid);
        stderr_task.abort();
        String::new()
    };

    Ok(SandboxOutput {
        exit_code,
        timed_out,
        stdout,
        stderr,
        backend,
    })
}
