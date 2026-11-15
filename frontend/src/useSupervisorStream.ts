import { useEffect, useState } from "react";
import type { MuView, ServerMessage, SupervisorView } from "./types";

const EMPTY: SupervisorView = {
  connection: "connecting",
  revision: -1,
  serverTimeMs: 0,
  catalogRevision: "",
  limits: null,
  mus: [],
  diagnostics: null,
};

/**
 * Canal WebSocket com o backend: começa por um snapshot e aplica deltas em
 * sequência. Lacuna de revisão -> pede novo snapshot (não desenha curva
 * incompleta em silêncio). Queda do backend -> mantém os dados e indica "offline".
 */
export function useSupervisorStream(): SupervisorView {
  const [view, setView] = useState<SupervisorView>(EMPTY);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let retry: number | undefined;
    let closed = false;
    let revision = -1;
    let historyMs = 60_000;
    const mus = new Map<string, MuView>();

    const publish = (message: ServerMessage) => {
      const horizon = message.server_time_ms - historyMs;
      for (const mu of mus.values()) {
        for (const points of Object.values(mu.channels)) {
          let drop = 0;
          // Preserva a última amostra válida mesmo fora da janela (exibida com sua idade).
          while (drop < points.length - 1 && points[drop][0] < horizon) drop++;
          if (drop) points.splice(0, drop);
        }
      }
      setView((previous) => ({
        ...previous,
        connection: "online",
        revision,
        serverTimeMs: message.server_time_ms,
        mus: [...mus.values()],
        diagnostics: message.diagnostics,
      }));
    };

    const onMessage = (event: MessageEvent<string>) => {
      const message = JSON.parse(event.data) as ServerMessage;
      if (message.kind === "snapshot") {
        mus.clear();
        for (const { channels, ...meta } of message.mus) mus.set(meta.mu_id, { meta, channels });
        revision = message.revision;
        historyMs = message.limits.history_seconds * 1000;
        setView((previous) => ({
          ...previous,
          catalogRevision: message.catalog_revision,
          limits: message.limits,
        }));
        publish(message);
        return;
      }
      if (message.from_revision !== revision) {
        socket?.send(JSON.stringify({ kind: "resync" }));
        return;
      }
      for (const { points, ...meta } of message.mus) {
        const mu = mus.get(meta.mu_id) ?? { meta, channels: {} };
        mu.meta = meta;
        for (const [channel, added] of Object.entries(points)) {
          (mu.channels[channel] ??= []).push(...added);
        }
        mus.set(meta.mu_id, mu); // MU nova entra sozinha, sem recarregar a página
      }
      revision = message.to_revision;
      publish(message);
    };

    const connect = () => {
      const scheme = location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${scheme}://${location.host}/ws`);
      socket.onmessage = onMessage;
      socket.onclose = () => {
        if (closed) return;
        setView((previous) => ({ ...previous, connection: "offline" }));
        retry = window.setTimeout(connect, 1000);
      };
    };

    connect();
    return () => {
      closed = true;
      window.clearTimeout(retry);
      socket?.close();
    };
  }, []);

  return view;
}
