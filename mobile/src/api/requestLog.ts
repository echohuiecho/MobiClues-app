export interface RequestRecord {
  id: string;
  endpoint: string;
  status: number;
  requestId: string | null;
  clientDurationMs: number;
  serverTimingsTotalMs: number | null;
  recordedAt: string;
}

/** The last 50 calls, for the admin Diagnostics screen. Holds no bodies, tokens, or images. */
export class RequestLog {
  static readonly capacity = 50;
  private entries: RequestRecord[] = [];
  private counter = 0;

  record(entry: Omit<RequestRecord, 'id' | 'recordedAt'> & { recordedAt?: string }): void {
    this.counter += 1;
    this.entries.push({
      ...entry,
      id: `req-${this.counter}`,
      recordedAt: entry.recordedAt ?? new Date().toISOString(),
    });
    if (this.entries.length > RequestLog.capacity) {
      this.entries.splice(0, this.entries.length - RequestLog.capacity);
    }
  }

  recent(): RequestRecord[] {
    return [...this.entries].reverse();
  }

  csv(): string {
    const lines = ['recorded_at,endpoint,status,request_id,client_duration_ms,server_timings_total_ms'];
    for (const entry of this.entries) {
      const endpoint = entry.endpoint.replaceAll(',', ' ');
      lines.push(
        [
          entry.recordedAt,
          endpoint,
          entry.status,
          entry.requestId ?? '',
          entry.clientDurationMs,
          entry.serverTimingsTotalMs ?? '',
        ].join(','),
      );
    }
    return lines.join('\n');
  }
}
