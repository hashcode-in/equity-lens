/**
 * Change-Data-Capture service via PostgreSQL LISTEN/NOTIFY.
 *
 * The SQL migration creates a trigger (trg_signal_inserted) that calls
 * pg_notify('new_signal', payload_json) on every INSERT into `signals`.
 *
 * This service:
 *   1. Opens a dedicated, non-pooled connection
 *   2. Issues LISTEN new_signal
 *   3. Passes each notification payload to the SignalProcessor
 *   4. Reconnects automatically on connection loss
 */
import { PoolClient } from "pg";
import { getCdcClient } from "../db/connection";
import { SignalNotification } from "../models/signal";
import { logger } from "../utils/logger";
import { metrics } from "../utils/metrics";

type SignalHandler = (notification: SignalNotification) => Promise<void>;

const RECONNECT_DELAY_MS = 2_000;
const MAX_RECONNECT_DELAY_MS = 30_000;

export class CdcService {
  private client: PoolClient | null = null;
  private running = false;
  private reconnectDelay = RECONNECT_DELAY_MS;

  constructor(private readonly handler: SignalHandler) {}

  async start(): Promise<void> {
    this.running = true;
    await this._connect();
  }

  stop(): void {
    this.running = false;
    this.client?.release();
    this.client = null;
    logger.info("CDC service stopped");
  }

  private async _connect(): Promise<void> {
    try {
      this.client = await getCdcClient();

      // Listen for new signals
      await this.client.query("LISTEN new_signal");
      logger.info("CDC service connected — listening on channel: new_signal");
      this.reconnectDelay = RECONNECT_DELAY_MS;
      metrics.cdcConnected.set(1);

      this.client.on("notification", async (msg) => {
        if (msg.channel !== "new_signal" || !msg.payload) return;

        try {
          const notification: SignalNotification = JSON.parse(msg.payload);
          metrics.signalsReceived.inc({ signal_type: notification.signal_type });
          logger.debug("CDC notification received", { id: notification.id, ticker: notification.ticker });
          await this.handler(notification);
        } catch (err) {
          logger.error("Failed to handle CDC notification", { err, payload: msg.payload });
        }
      });

      this.client.on("error", (err) => {
        logger.error("CDC client error", { err });
        metrics.cdcConnected.set(0);
        if (this.running) {
          this._scheduleReconnect();
        }
      });

      this.client.on("end", () => {
        logger.warn("CDC client connection ended");
        metrics.cdcConnected.set(0);
        if (this.running) {
          this._scheduleReconnect();
        }
      });
    } catch (err) {
      logger.error("CDC connection failed", { err });
      metrics.cdcConnected.set(0);
      if (this.running) {
        this._scheduleReconnect();
      }
    }
  }

  private _scheduleReconnect(): void {
    logger.info(`CDC reconnecting in ${this.reconnectDelay}ms...`);
    setTimeout(async () => {
      if (this.running) {
        await this._connect();
      }
    }, this.reconnectDelay);

    // Exponential backoff with cap
    this.reconnectDelay = Math.min(this.reconnectDelay * 2, MAX_RECONNECT_DELAY_MS);
  }
}
