//! Single-writer SQLite WAL ledger actor (`powerd` exclusive ownership of `ledger.db`).

use std::path::Path;

use power_ledger::models::{AppendCommand, LedgerError, LedgerVerificationResult, ProjectEvent};
use power_ledger::phase4::{ProjectState, replay_historical_governance};
use power_ledger::store::SqliteLedgerStore;
use tokio::sync::{broadcast, mpsc, oneshot};

enum LedgerRequest {
    Append {
        cmd: Box<AppendCommand>,
        reply: oneshot::Sender<Result<ProjectEvent, LedgerError>>,
    },
    Verify {
        project_id: String,
        reply: oneshot::Sender<LedgerVerificationResult>,
    },
    Replay {
        project_id: String,
        from_sequence: u64,
        reply: oneshot::Sender<Result<Vec<ProjectEvent>, LedgerError>>,
    },
    HistoricalState {
        project_id: String,
        reply: oneshot::Sender<Result<ProjectState, String>>,
    },
    PragmaHealth {
        reply: oneshot::Sender<Result<(String, i64, i64), LedgerError>>,
    },
}

/// Cloneable async handle to the single-writer [`SqliteLedgerStore`] actor.
#[derive(Clone)]
pub struct LedgerHandle {
    tx: mpsc::Sender<LedgerRequest>,
    events_tx: broadcast::Sender<ProjectEvent>,
}

impl LedgerHandle {
    /// Spawn the dedicated OS writer thread owning `ledger_db_path`.
    pub fn open(ledger_db_path: &Path) -> Result<Self, LedgerError> {
        let store = if ledger_db_path.to_string_lossy() == ":memory:" {
            SqliteLedgerStore::open_in_memory()?
        } else {
            SqliteLedgerStore::open(ledger_db_path)?
        };
        Ok(Self::spawn_with_store(store))
    }

    fn spawn_with_store(mut store: SqliteLedgerStore) -> Self {
        let (tx, mut rx) = mpsc::channel::<LedgerRequest>(256);
        let (events_tx, _) = broadcast::channel::<ProjectEvent>(256);
        let broadcast_clone = events_tx.clone();

        std::thread::Builder::new()
            .name("powerd-ledger-writer".to_owned())
            .spawn(move || {
                while let Some(req) = rx.blocking_recv() {
                    handle_ledger_request(&mut store, &broadcast_clone, req);
                }
            })
            .expect("spawn ledger writer thread");

        Self { tx, events_tx }
    }

    /// Subscribe to newly committed ledger events for live WebSocket fan-out.
    #[must_use]
    pub fn subscribe(&self) -> broadcast::Receiver<ProjectEvent> {
        self.events_tx.subscribe()
    }

    /// Atomically append an event through the sole ledger writer.
    pub async fn append(&self, cmd: AppendCommand) -> Result<ProjectEvent, String> {
        let (reply, rx) = oneshot::channel();
        self.tx
            .send(LedgerRequest::Append {
                cmd: Box::new(cmd),
                reply,
            })
            .await
            .map_err(|_| "ledger actor shut down".to_owned())?;
        rx.await
            .map_err(|_| "ledger actor dropped reply".to_owned())?
            .map_err(|e| e.to_string())
    }

    /// Verify chain integrity for `project_id`.
    pub async fn verify(&self, project_id: &str) -> Result<LedgerVerificationResult, String> {
        let (reply, rx) = oneshot::channel();
        self.tx
            .send(LedgerRequest::Verify {
                project_id: project_id.to_owned(),
                reply,
            })
            .await
            .map_err(|_| "ledger actor shut down".to_owned())?;
        rx.await
            .map_err(|_| "ledger actor dropped reply".to_owned())
    }

    /// Replay events for `project_id` starting from `from_sequence`.
    pub async fn replay(
        &self,
        project_id: &str,
        from_sequence: u64,
    ) -> Result<Vec<ProjectEvent>, String> {
        let (reply, rx) = oneshot::channel();
        self.tx
            .send(LedgerRequest::Replay {
                project_id: project_id.to_owned(),
                from_sequence,
                reply,
            })
            .await
            .map_err(|_| "ledger actor shut down".to_owned())?;
        rx.await
            .map_err(|_| "ledger actor dropped reply".to_owned())?
            .map_err(|e| e.to_string())
    }

    /// Replay and reduce Phase-4 historical governance state for `project_id`.
    pub async fn historical_state(&self, project_id: &str) -> Result<ProjectState, String> {
        let (reply, rx) = oneshot::channel();
        self.tx
            .send(LedgerRequest::HistoricalState {
                project_id: project_id.to_owned(),
                reply,
            })
            .await
            .map_err(|_| "ledger actor shut down".to_owned())?;
        rx.await
            .map_err(|_| "ledger actor dropped reply".to_owned())?
    }

    /// Query active SQLite WAL and synchronous pragma status.
    pub async fn pragma_health(&self) -> Result<(String, i64, i64), String> {
        let (reply, rx) = oneshot::channel();
        self.tx
            .send(LedgerRequest::PragmaHealth { reply })
            .await
            .map_err(|_| "ledger actor shut down".to_owned())?;
        rx.await
            .map_err(|_| "ledger actor dropped reply".to_owned())?
            .map_err(|e| e.to_string())
    }
}

fn handle_ledger_request(
    store: &mut SqliteLedgerStore,
    events_tx: &broadcast::Sender<ProjectEvent>,
    req: LedgerRequest,
) {
    match req {
        LedgerRequest::Append { cmd, reply } => {
            let res = store.append(*cmd);
            if let Ok(ref ev) = res {
                let _ = events_tx.send(ev.clone());
            }
            let _ = reply.send(res);
        }
        LedgerRequest::Verify { project_id, reply } => {
            let _ = reply.send(store.verify(&project_id));
        }
        LedgerRequest::Replay {
            project_id,
            from_sequence,
            reply,
        } => {
            let _ = reply.send(store.replay(&project_id, from_sequence));
        }
        LedgerRequest::HistoricalState { project_id, reply } => {
            let res = match store.replay(&project_id, 1) {
                Ok(events) => {
                    replay_historical_governance(&project_id, &events).map_err(|e| e.to_string())
                }
                Err(e) => Err(e.to_string()),
            };
            let _ = reply.send(res);
        }
        LedgerRequest::PragmaHealth { reply } => {
            let _ = reply.send(store.pragma_status());
        }
    }
}
