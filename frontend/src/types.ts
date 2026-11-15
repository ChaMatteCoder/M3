// Contrato interno backend -> UI (snapshot + deltas). Não é o SCTR-JSON da rede.
export type Point = [timeMs: number, valueA: number];

export interface MuMeta {
  mu_id: string;
  asset_id: string | null;
  linked: boolean;
  session_id: string;
  quantity: string;
  unit: string;
  time_reference: string;
  measured_at: string | null;
  age_ms: number;
  quality: "good" | "stale";
  history_truncated: number;
}

export interface Diagnostics {
  counters: Record<string, number>;
  queue_depth: number;
  ui_clients: number;
  recent_rejections: { t: number; origin: string; code: string; detail: string }[];
}

export interface Limits {
  history_seconds: number;
  ui_update_ms: number;
  state_stale_ms: number;
  max_mus: number;
}

export interface SnapshotMessage {
  kind: "snapshot";
  revision: number;
  server_time_ms: number;
  catalog_revision: string;
  limits: Limits;
  mus: (MuMeta & { channels: Record<string, Point[]> })[];
  diagnostics: Diagnostics;
}

export interface DeltaMessage {
  kind: "delta";
  from_revision: number;
  to_revision: number;
  server_time_ms: number;
  mus: (MuMeta & { points: Record<string, Point[]> })[];
  diagnostics: Diagnostics;
}

export type ServerMessage = SnapshotMessage | DeltaMessage;

export interface MuView {
  meta: MuMeta;
  channels: Record<string, Point[]>;
}

export interface SupervisorView {
  connection: "connecting" | "online" | "offline";
  revision: number;
  serverTimeMs: number;
  catalogRevision: string;
  limits: Limits | null;
  mus: MuView[];
  diagnostics: Diagnostics | null;
}
