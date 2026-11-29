import { randomUUID } from 'expo-crypto';
import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

export interface TokenStore {
  deviceId(): Promise<string>;
  replaceDeviceId(id: string): Promise<void>;
  token(): Promise<string | null>;
  saveToken(token: string): Promise<void>;
  clearToken(): Promise<void>;
  displayName(): Promise<string>;
  saveDisplayName(name: string): Promise<void>;
}

const DEFAULT_NAME = 'Explorer';

export class MemoryTokenStore implements TokenStore {
  constructor(
    private identifier: string = randomUUID(),
    private bearer: string | null = null,
    private name: string = DEFAULT_NAME,
  ) {}

  async deviceId() {
    return this.identifier;
  }
  async replaceDeviceId(id: string) {
    this.identifier = id;
    this.bearer = null;
  }
  async token() {
    return this.bearer;
  }
  async saveToken(token: string) {
    this.bearer = token;
  }
  async clearToken() {
    this.bearer = null;
  }
  async displayName() {
    return this.name;
  }
  async saveDisplayName(name: string) {
    this.name = name;
  }
}

/** Keychain on iOS, Keystore-backed storage on Android. Mirrors KeychainTokenStore.swift. */
export class SecureTokenStore implements TokenStore {
  private static readonly options: SecureStore.SecureStoreOptions = {
    keychainService: 'app.mobiclues.credentials',
    keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK,
  };
  private static readonly deviceKey = 'device-id';
  private static readonly tokenKey = 'bearer-token';
  private static readonly nameKey = 'display-name';

  private read(key: string) {
    return SecureStore.getItemAsync(key, SecureTokenStore.options);
  }
  private write(key: string, value: string) {
    return SecureStore.setItemAsync(key, value, SecureTokenStore.options);
  }
  private remove(key: string) {
    return SecureStore.deleteItemAsync(key, SecureTokenStore.options);
  }

  async deviceId() {
    const saved = await this.read(SecureTokenStore.deviceKey);
    if (saved) return saved;
    const created = randomUUID();
    await this.write(SecureTokenStore.deviceKey, created);
    return created;
  }
  async replaceDeviceId(id: string) {
    await this.write(SecureTokenStore.deviceKey, id);
    await this.remove(SecureTokenStore.tokenKey);
  }
  token() {
    return this.read(SecureTokenStore.tokenKey);
  }
  saveToken(token: string) {
    return this.write(SecureTokenStore.tokenKey, token);
  }
  clearToken() {
    return this.remove(SecureTokenStore.tokenKey);
  }
  async displayName() {
    const name = await this.read(SecureTokenStore.nameKey);
    return name ? name : DEFAULT_NAME;
  }
  saveDisplayName(name: string) {
    return this.write(SecureTokenStore.nameKey, name);
  }
}

/** SecureStore has no web implementation, so the web preview keeps credentials in memory only. */
export function makeTokenStore(): TokenStore {
  return Platform.OS === 'web' ? new MemoryTokenStore() : new SecureTokenStore();
}
