import { Platform } from "react-native";
import * as SecureStore from "expo-secure-store";

// expo-secure-store is a no-op stub on web, so web falls back to localStorage.
// Native keeps the platform secure store.
const WEB_KEY = "tradeguard_token";
const WEB_REFRESH_KEY = "tradeguard_refresh_token";

function webStorage(): Storage | null {
  try {
    return (globalThis as any).localStorage ?? null;
  } catch {
    return null;
  }
}

function secureStorage(key: string) {
  return {
    async getItem(): Promise<string | null> {
      if (Platform.OS === "web") return webStorage()?.getItem(key) ?? null;
      return SecureStore.getItemAsync(key);
    },
    async setItem(value: string): Promise<void> {
      if (Platform.OS === "web") {
        webStorage()?.setItem(key, value);
        return;
      }
      return SecureStore.setItemAsync(key, value);
    },
    async removeItem(): Promise<void> {
      if (Platform.OS === "web") {
        webStorage()?.removeItem(key);
        return;
      }
      return SecureStore.deleteItemAsync(key);
    },
  };
}

export const tokenStorage = secureStorage(WEB_KEY);
// Rotating refresh credential for the session; only used to obtain a new
// access token after the API rejects an expired one.
export const refreshStorage = secureStorage(WEB_REFRESH_KEY);
