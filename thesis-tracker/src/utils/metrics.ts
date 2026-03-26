import client from "prom-client";

const register = client.register;
client.collectDefaultMetrics({ register });

export const metrics = {
  cdcConnected: new client.Gauge({
    name: "thesis_tracker_cdc_connected",
    help: "1 if CDC (pg LISTEN) connection is active",
  }),

  signalsReceived: new client.Counter({
    name: "thesis_tracker_signals_received_total",
    help: "Total signals received via CDC",
    labelNames: ["signal_type"],
  }),

  signalProcessingLatency: new client.Histogram({
    name: "thesis_tracker_signal_processing_seconds",
    help: "End-to-end latency for processing a signal against all theses",
    buckets: [0.05, 0.1, 0.25, 0.5, 1, 2, 5],
  }),

  alertsFired: new client.Counter({
    name: "thesis_tracker_alerts_fired_total",
    help: "Total thesis alerts fired (above threshold)",
  }),

  alertsByImpact: new client.Counter({
    name: "thesis_tracker_alerts_by_impact_total",
    help: "Alerts broken down by impact classification",
    labelNames: ["impact"],
  }),
};

export { register };
