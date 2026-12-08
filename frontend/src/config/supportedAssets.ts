import type { SupportedPredictionSymbol } from "../types/prediction";

export interface SupportedPredictionAsset {
  symbol: SupportedPredictionSymbol;
  routeSymbol: SupportedPredictionSymbol;
  apiSymbol: SupportedPredictionSymbol;
  displayName: string;
  market: string;
  cadence: string;
}

const BTC_HOURLY_CUTOVER = "2026-04-15";
const BTC_DEFAULT_CADENCE = new Date().toISOString().slice(0, 10) >= BTC_HOURLY_CUTOVER
  ? "Next 1H close"
  : "Next daily close";

const ALL_PREDICTION_ASSETS: SupportedPredictionAsset[] = [
  {
    symbol: "GOLD",
    routeSymbol: "GOLD",
    apiSymbol: "GOLD",
    displayName: "Gold",
    market: "XAU/USD",
    cadence: "Next daily close",
  },
  {
    symbol: "EURUSD",
    routeSymbol: "EURUSD",
    apiSymbol: "EURUSD",
    displayName: "Euro / U.S. Dollar",
    market: "EUR/USD",
    cadence: "Next daily close",
  },
  {
    symbol: "BTC",
    routeSymbol: "BTC",
    apiSymbol: "BTC",
    displayName: "Bitcoin",
    market: "BTC/USD",
    cadence: BTC_DEFAULT_CADENCE,
  },
  {
    symbol: "SILVER",
    routeSymbol: "SILVER",
    apiSymbol: "SILVER",
    displayName: "Silver",
    market: "XAG/USD",
    cadence: "Next daily close",
  },
];

// Silver stays hidden until the backend can serve it (backend ENABLE_XAG=1,
// which needs a Twelve Data plan that includes XAG/USD). Set
// VITE_ENABLE_SILVER=1 in the frontend environment at the same time.
const SILVER_ENABLED = (import.meta as any).env?.VITE_ENABLE_SILVER === "1";

export const SUPPORTED_PREDICTION_ASSETS: SupportedPredictionAsset[] =
  ALL_PREDICTION_ASSETS.filter((asset) => asset.symbol !== "SILVER" || SILVER_ENABLED);

const SUPPORTED_LOOKUP = new Map<string, SupportedPredictionAsset>();
for (const asset of SUPPORTED_PREDICTION_ASSETS) {
  for (const alias of [
    asset.symbol,
    asset.routeSymbol,
    asset.apiSymbol,
    asset.market,
  ]) {
    SUPPORTED_LOOKUP.set(alias.toUpperCase(), asset);
  }
}

SUPPORTED_LOOKUP.set("XAUUSD", SUPPORTED_PREDICTION_ASSETS[0]);
SUPPORTED_LOOKUP.set("XAU/USD", SUPPORTED_PREDICTION_ASSETS[0]);
if (SILVER_ENABLED) {
  SUPPORTED_LOOKUP.set("XAGUSD", ALL_PREDICTION_ASSETS[3]);
  SUPPORTED_LOOKUP.set("XAG/USD", ALL_PREDICTION_ASSETS[3]);
}
SUPPORTED_LOOKUP.set("BTCUSD", SUPPORTED_PREDICTION_ASSETS[2]);
SUPPORTED_LOOKUP.set("BTC/USDT", SUPPORTED_PREDICTION_ASSETS[2]);
SUPPORTED_LOOKUP.set("BTCUSDT", SUPPORTED_PREDICTION_ASSETS[2]);
SUPPORTED_LOOKUP.set("BTC/USD", SUPPORTED_PREDICTION_ASSETS[2]);
SUPPORTED_LOOKUP.set("EUR/USD", SUPPORTED_PREDICTION_ASSETS[1]);

export function getSupportedPredictionAsset(symbol: string): SupportedPredictionAsset | null {
  return SUPPORTED_LOOKUP.get((symbol || "").trim().toUpperCase()) ?? null;
}

export function isSupportedPredictionAsset(symbol: string): boolean {
  return getSupportedPredictionAsset(symbol) !== null;
}
