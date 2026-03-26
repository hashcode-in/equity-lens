import { Pool, PoolClient } from "pg";
import { config } from "../config";

export const pool = new Pool({
  connectionString: config.DATABASE_URL,
  max: 10,
  idleTimeoutMillis: 30_000,
  connectionTimeoutMillis: 5_000,
});

pool.on("error", (err) => {
  console.error("Unexpected pg pool error:", err);
});

/**
 * Dedicated connection for LISTEN/NOTIFY (CDC).
 * Must NOT be returned to the pool — pg LISTEN is connection-scoped.
 */
export async function getCdcClient(): Promise<PoolClient> {
  const client = await pool.connect();
  return client;
}

export async function query<T = Record<string, unknown>>(
  sql: string,
  params: unknown[] = []
): Promise<T[]> {
  const result = await pool.query(sql, params);
  return result.rows as T[];
}
