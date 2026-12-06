//! `power` CLI & `mcp-proxy` entrypoint (full runtime implemented in Phase 4).
#![forbid(unsafe_code)]

use clap::{Parser, Subcommand};

#[derive(Debug, Parser)]
#[command(name = "power", version, about = "POWER control plane CLI")]
struct Cli {
    #[command(subcommand)]
    command: Option<Commands>,
}

#[derive(Debug, Subcommand)]
enum Commands {
    /// Print daemon/client scaffold status.
    Status,
}

fn main() {
    let cli = Cli::parse();
    match cli.command {
        Some(Commands::Status) | None => {
            println!("power-cli scaffold v{}", env!("CARGO_PKG_VERSION"));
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
