/**
 * Who is signed in. Players sign in with email and password through Supabase Auth; the server
 * verifies the Supabase access token on every request.
 *
 * `AuthSession` is the small surface the rest of the app uses. `SupabaseSession` (supabaseSession.ts)
 * is the real one; `MemorySession` backs tests and the mock server.
 */

export interface AuthSession {
  /** A current access token, refreshed when needed, or null when signed out. */
  token(): Promise<string | null>;
  signIn(email: string, password: string): Promise<void>;
  signOut(): Promise<void>;
  /** Called with the new token whenever it changes (sign-in, refresh, sign-out). */
  onChange(listener: (token: string | null) => void): () => void;
}

/** The learner-facing reason a sign-in failed. */
export class SignInError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'SignInError';
  }
}

export class MemorySession implements AuthSession {
  private listeners = new Set<(token: string | null) => void>();

  constructor(private bearer: string | null = null) {}

  async token() {
    return this.bearer;
  }

  async signIn(_email: string, _password: string) {
    this.set(this.bearer ?? 'memory-token');
  }

  async signOut() {
    this.set(null);
  }

  set(token: string | null) {
    this.bearer = token;
    for (const listener of this.listeners) listener(token);
  }

  onChange(listener: (token: string | null) => void) {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }
}

export interface SupabaseConfig {
  url: string;
  anonKey: string;
}

/** The public project URL and anon key baked into the build, or null if they're missing. */
export function supabaseConfig(): SupabaseConfig | null {
  const url = (process.env.EXPO_PUBLIC_SUPABASE_URL ?? '').trim();
  const anonKey = (process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY ?? '').trim();
  return url && anonKey ? { url, anonKey } : null;
}
