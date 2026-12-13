export type TradingSession = {enabled:boolean;start_hour_utc:number;end_hour_utc:number;weekdays:number[];environments:("demo"|"live")[]};
import {refreshStorage, tokenStorage} from "./store";
import {jstage} from "./crashjournal";

const API_BASE_URL = process.env.EXPO_PUBLIC_API_URL ?? "https://tradeguard-api.fastapicloud.dev";

type AuthSession = {token:string; refresh_token?:string; refresh_expires_in?:number; user:any};

// Single-flight refresh: concurrent 401s share one rotation instead of
// racing (and tripping the server's reuse detection).
let refreshInFlight: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const stored = await refreshStorage.getItem();
        if (!stored) return null;
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 15000);
        try {
          const response = await fetch(API_BASE_URL + "/v1/auth/refresh", {
            method: "POST",
            signal: controller.signal,
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({refresh_token: stored})
          });
          if (!response.ok) return null;
          const data = await response.json();
          if (!data?.token) return null;
          await tokenStorage.setItem(data.token);
          if (data.refresh_token) await refreshStorage.setItem(data.refresh_token);
          return data.token as string;
        } finally {
          clearTimeout(timeout);
        }
      } catch {
        return null;
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

async function request<T>(path: string, init?: RequestInit, auth = true): Promise<T> {
  const token = auth ? await tokenStorage.getItem() : null;
  const send = async (bearer: string | null): Promise<Response> => {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      return await fetch(API_BASE_URL + path, {
        ...init,
        signal: controller.signal,
        headers: {
          "Content-Type": "application/json",
          ...(bearer ? { Authorization: `Bearer ${bearer}` } : {}),
          ...(init?.headers ?? {})
        }
      });
    } catch (error) {
      if (controller.signal.aborted) {
        throw new Error("TradeGuard API request timed out after 15 seconds. If this was a trading or close action, the outcome may be unknown; verify the cTrader account before retrying.");
      }
      throw error;
    } finally {
      clearTimeout(timeout);
    }
  };
  try {
    let response = await send(token);
    // Expired access token: rotate the refresh token once and retry.
    if (response.status === 401 && auth && token) {
      const fresh = await refreshAccessToken();
      if (fresh) response = await send(fresh);
    }
    if (!response.ok) {
      const raw = await response.text();
      let message = raw;
      try {
        const parsed = JSON.parse(raw);
        message = parsed?.detail ?? parsed?.message ?? raw;
      } catch {}
      throw new Error(message);
    }
    return await response.json() as T;
  } catch (error) {
    try { jstage("api_error", { path: path, message: String((error as any)?.message ?? error).slice(0, 200) }); } catch {}
    throw error;
  }
}

type MarketStreamStatus = "LIVE" | "RECONNECTING" | "OFFLINE";
type MarketStreamSubscriber = {
  symbol: string;
  onTick: (tick: any) => void;
  onState?: (state: MarketStreamStatus) => void;
};

let marketStreamSocket: WebSocket | null = null;
let marketStreamToken: string | null = null;
let marketStreamRetry: ReturnType<typeof setTimeout> | null = null;
// Short-lived single-purpose tickets keep the long-lived API token out of
// WebSocket URLs (and therefore proxy/access logs).
let marketStreamTicket: { value: string; expiresAt: number } | null = null;
let marketStreamOpening = false;
let nextMarketStreamSubscriberId = 1;
const marketStreamSubscribers = new Map<number, MarketStreamSubscriber>();

function normalizeMarketSymbol(value: unknown): string {
  return String(value ?? "").toUpperCase().replace(/[^A-Z0-9]/g, "");
}

function isFreshBrokerTimestamp(value: unknown, now = Date.now()): boolean {
  const raw = Number(value);
  if (!Number.isFinite(raw) || raw <= 0) return false;
  const timestampMs = raw > 100000000000 ? raw : raw * 1000;
  const ageMs = now - timestampMs;
  // Reject stale quotes and materially future-dated broker events.
  return ageMs <= 120000 && ageMs >= -30000;
}

function notifyMarketStreamState(state: MarketStreamStatus): void {
  marketStreamSubscribers.forEach(subscriber => {
    try { subscriber.onState?.(state); } catch {}
  });
}

function stopMarketStreamSocket(): void {
  if (marketStreamRetry) {
    clearTimeout(marketStreamRetry);
    marketStreamRetry = null;
  }
  const socket = marketStreamSocket;
  marketStreamSocket = null;
  if (socket) {
    socket.onopen = null;
    socket.onmessage = null;
    socket.onerror = null;
    socket.onclose = null;
    try { socket.close(); } catch {}
  }
}

function scheduleMarketStreamRetry(token: string): void {
  if (marketStreamRetry || marketStreamSubscribers.size === 0) return;
  marketStreamRetry = setTimeout(() => {
    marketStreamRetry = null;
    if (marketStreamToken === token && marketStreamSubscribers.size > 0) {
      void openMarketStream(token);
    }
  }, 3000);
}

let wsLogCount = 0;
function wsLog(stage: string): void {
  try {
    if (wsLogCount < 12) {
      wsLogCount += 1;
      jstage(stage, { url: API_BASE_URL.replace(/^https?/, "") });
    }
  } catch {}
}

async function openMarketStream(token: string): Promise<void> {
  if (!token || marketStreamSocket || marketStreamOpening || marketStreamSubscribers.size === 0) return;
  marketStreamOpening = true;
  notifyMarketStreamState("RECONNECTING");
  try {
    const now = Date.now();
    if (!marketStreamTicket || marketStreamTicket.expiresAt <= now + 20000) {
      const issued = await api.streamTicket();
      marketStreamTicket = {
        value: issued.ticket,
        expiresAt: now + (Number(issued.expires_in) || 120) * 1000,
      };
    }
    if (marketStreamToken !== token || marketStreamSocket || marketStreamSubscribers.size === 0) return;
    const wsBase = API_BASE_URL.replace(/^http:/, "ws:").replace(/^https:/, "wss:");
    let socket: WebSocket;
    try {
      socket = new WebSocket(`${wsBase}/v1/ctrader/market-stream?ticket=${encodeURIComponent(marketStreamTicket.value)}`);
    } catch {
      scheduleMarketStreamRetry(token);
      return;
    }
    attachMarketStreamHandlers(socket, token);
  } catch {
    // Ticket issuance failed (offline/expired session): back off and retry.
    marketStreamTicket = null;
    scheduleMarketStreamRetry(token);
  } finally {
    marketStreamOpening = false;
  }
}

function attachMarketStreamHandlers(socket: WebSocket, token: string): void {
  marketStreamSocket = socket;

  // Opening a socket is not proof of market data. Subscribers turn LIVE only
  // after receiving a real quote for their own selected symbol.
  socket.onopen = () => wsLog("ws_open");
  socket.onmessage = event => {
    if (marketStreamSocket !== socket) return;
    try {
      const payload = JSON.parse(event.data);
      if (payload?.type === "stream_error") {
        notifyMarketStreamState("OFFLINE");
        // A stream-level error may arrive without the server closing the socket.
        // Close it explicitly so onclose can schedule the normal reconnect path.
        try { socket.close(); } catch {}
        return;
      }
      if (payload?.type !== "tick" || payload?.provider !== "ctrader" || !payload?.symbol) return;
      // A socket message is not proof of a usable quote. Keep the UI out of
      // LIVE state for malformed/empty prices or missing broker timestamps.
      const price = Number(payload.price);
      const tickTime = payload.time_msc ?? payload.time;
      if (!Number.isFinite(price) || price <= 0 || !isFreshBrokerTimestamp(tickTime)) return;
      const key = normalizeMarketSymbol(payload.symbol);
      marketStreamSubscribers.forEach(subscriber => {
        // Subscribers registered without a symbol receive every tick.
        if (subscriber.symbol && normalizeMarketSymbol(subscriber.symbol) !== key) return;
        try {
          subscriber.onTick(payload);
          subscriber.onState?.("LIVE");
        } catch {}
      });
    } catch {}
  };
  socket.onerror = () => {
    wsLog("ws_error");
    if (marketStreamSocket === socket) notifyMarketStreamState("RECONNECTING");
  };
  socket.onclose = () => {
    wsLog("ws_close");
    if (marketStreamSocket !== socket) return;
    marketStreamSocket = null;
    // The next attempt mints a fresh ticket; the previous one may be expired
    // or rejected by the server.
    marketStreamTicket = null;
    if (marketStreamSubscribers.size > 0 && marketStreamToken === token) {
      notifyMarketStreamState("RECONNECTING");
      scheduleMarketStreamRetry(token);
    } else {
      notifyMarketStreamState("OFFLINE");
    }
  };
}

function ensureMarketStream(token: string): void {
  if (marketStreamToken !== token) {
    stopMarketStreamSocket();
    marketStreamToken = token;
    marketStreamTicket = null;
  }
  if (!marketStreamSocket && !marketStreamRetry) void openMarketStream(token);
}

export const api = {
  register: (body: {email:string;password:string;display_name?:string}) => request<AuthSession>("/v1/auth/register",{method:"POST",body:JSON.stringify(body)},false),
  login: (body: {email:string;password:string}) => request<AuthSession>("/v1/auth/login",{method:"POST",body:JSON.stringify(body)},false),
  saveToken: (token:string) => tokenStorage.setItem(token),
  saveRefresh: (refresh?:string|null) => refresh ? refreshStorage.setItem(refresh) : Promise.resolve(),
  clearToken: async () => { await Promise.all([tokenStorage.removeItem(), refreshStorage.removeItem()]); },
  logoutAll: () => request<{ok:boolean;token_version:number;message:string}>("/v1/auth/logout-all",{method:"POST"}),
  changePassword: (body:{current_password:string;new_password:string}) => request<{ok:boolean;token:string;refresh_token?:string;refresh_expires_in?:number;token_version:number;message:string}>("/v1/auth/password",{method:"POST",body:JSON.stringify(body)}),
  deleteAccount: (password:string) => request<{deleted:boolean;message:string}>("/v1/auth/account",{method:"DELETE",body:JSON.stringify({password})}),
  sessions: () => request<{sessions:{id:string;user_agent:string|null;created_at:string;last_seen_at:string;current:boolean}[]}>("/v1/auth/sessions"),
  revokeSession: (id:string) => request<{ok:boolean;id:string}>(`/v1/auth/sessions/${encodeURIComponent(id)}`,{method:"DELETE"}),
  hasToken: () => tokenStorage.getItem(),
  account: () => request("/v1/account"),
  me: () => request<{user:{id:string;email:string;display_name?:string|null}}>("/v1/auth/me"),
  ctraderOAuthStart: () => request<{authorization_url:string}>("/v1/ctrader/oauth/start"),
  ctraderStatus: () => request<any>("/v1/ctrader/oauth/status"),
  ctraderConnection: () => request<any>("/v1/ctrader/connection"),
  ctraderAccount: () => request<any>("/v1/ctrader/account"),
  ctraderAccounts: () => request<any>("/v1/ctrader/accounts"),
  ctraderSelectAccount: (account_id:number) => request<any>("/v1/ctrader/accounts/select",{method:"POST",body:JSON.stringify({account_id})}),
  closeAllCTraderPositions: () => request<any>("/v1/ctrader/positions/close-all", { method: "POST", body: JSON.stringify({ confirmation: "CLOSE_ALL" }) }),
  markets: () => request("/v1/markets"),
  equityHistory: (limit = 48) => request<{ points: number[] }>(`/v1/equity-history?limit=${limit}`),
  marketCandles: (symbol:string, interval:"5m"|"15m"|"1h"="5m", limit=120) => request<any>(`/v1/markets/${encodeURIComponent(symbol)}/candles?interval=${interval}&limit=${limit}`),
  marketStream: async (onTick:(tick:any)=>void,onState?:(state:MarketStreamStatus)=>void,symbol="") => {
    const token = await tokenStorage.getItem();
    if (!token) {
      onState?.("OFFLINE");
      return () => {};
    }
    const id = nextMarketStreamSubscriberId++;
    const subscriber: MarketStreamSubscriber = { symbol, onTick, onState };
    marketStreamSubscribers.set(id, subscriber);
    ensureMarketStream(token);
    let active = true;
    return () => {
      if (!active) return;
      active = false;
      marketStreamSubscribers.delete(id);
      try { onState?.("OFFLINE"); } catch {}
      if (marketStreamSubscribers.size === 0) {
        stopMarketStreamSocket();
        marketStreamToken = null;
      }
    };
  },
  strategyBacktest: (symbol:string, interval:"5m"|"15m"|"1h"="15m") => request<any>(`/v1/strategy/backtest?symbol=${encodeURIComponent(symbol)}&interval=${interval}&limit=800`),
  strategyValidate: (symbol:string, costR=0) => request<any>(`/v1/strategy/validate?symbol=${encodeURIComponent(symbol)}&cost_r=${costR}&limit_5m=5000`),
  strategyLive: (symbol:string) => request<any>(`/v1/strategy/live?symbol=${encodeURIComponent(symbol)}`),
  streamTicket: () => request<{ticket:string;expires_in:number}>("/v1/auth/stream-ticket"),
  strategyReviews: () => request<any>("/v1/strategy/reviews"),
  journal: (limit=50) => request<any>(`/v1/journal?limit=${limit}`),
  journalStats: () => request<any>("/v1/journal/stats"),
  addJournal: (body:any) => request<any>("/v1/journal",{method:"POST",body:JSON.stringify(body)}),
  deleteJournal: (id:number) => request<any>(`/v1/journal/${id}`,{method:"DELETE"}),
  signals: () => request("/v1/signals"),
  bot: () => request("/v1/bot"),
  tradingSession: () => request<TradingSession>("/v1/bot/trading-session"),
  updateTradingSession: (body: TradingSession) => request<TradingSession>("/v1/bot/trading-session", {method:"PUT", body:JSON.stringify(body)}),
  startBot: () => request("/v1/bot/start", { method: "POST" }),
  stopBot: () => request("/v1/bot/stop", { method: "POST" }),
  updateMode: (mode: string) => request("/v1/bot/mode", { method: "PUT", body: JSON.stringify({ mode }) }),
  aiApproval: () => request("/v1/bot/ai-approval"),
  updateAiApproval: (body: {enabled:boolean;min_score:number}) => request("/v1/bot/ai-approval", { method: "PUT", body: JSON.stringify(body) }),
  savePushToken: (token: string) => request<{ok:boolean;message?:string}>("/v1/notifications/token", { method: "POST", body: JSON.stringify({ token }) }),
  notificationStatus: () => request<{registered:boolean;registered_at?:string|null;provider:string}>("/v1/notifications/status"),
  testNotification: () => request<{ok:boolean;message:string;provider:string;id?:string}>("/v1/notifications/test", { method: "POST" }),
  notificationEvents: () => request("/v1/notifications/events"),
  emergencyStop: () => request("/v1/bot/emergency-stop", { method: "POST" }),
  resetEmergency: () => request("/v1/bot/reset-emergency", { method: "POST" }),
  updateRisk: (body: unknown) => request("/v1/bot/risk", { method: "PUT", body: JSON.stringify(body) }),
  riskAck: () => request<{acknowledged:boolean}>("/v1/bot/risk-acknowledgement"),
  ackRiskProfile: () => request<{acknowledged:boolean}>("/v1/bot/risk-acknowledgement", { method: "PUT", body: JSON.stringify({acknowledged:true}) }),
  riskCheck: (signal: unknown) => request("/v1/risk/check", { method: "POST", body: JSON.stringify(signal) }),
  trades: (status?: string) => request(`/v1/trades${status ? `?status=${status}` : ""}`),
  openTrade: (signal: unknown) => request<any>("/v1/trades/open", { method: "POST", body: JSON.stringify(signal) }),
  bridgeCommand: (id: number) => request<any>(`/v1/trades/command/${id}`),
  closeTrade: (id: number) => request(`/v1/trades/${id}/close`, { method: "POST" }),
  closeCTraderPosition: (positionId: number, volume: number) => request<any>(`/v1/trades/ctrader/${positionId}/close`, { method: "POST", body: JSON.stringify({ volume }) }),
  cTraderCommand: (id: number) => request<any>(`/v1/trades/ctrader/command/${id}`),
  closeAll: () => request<any>("/v1/ctrader/positions/close-all", { method: "POST", body: JSON.stringify({ confirmation: "CLOSE_ALL" }) })
};
