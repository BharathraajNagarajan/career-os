import { apiFetch } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];

export type HomeData = Schemas["HomeResponse"];
export type HomeGroupData = Schemas["GroupResponse"];
export type AttentionItem = Schemas["AttentionItem"];
export type HomeGroupKey = Schemas["HomeGroup"];

export const HOME_KEY = ["home"] as const;

export function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export async function fetchHome(tz: string, signal?: AbortSignal): Promise<HomeData> {
  const response = await apiFetch(`/api/v1/home?tz=${encodeURIComponent(tz)}`, {
    signal: signal ?? null,
  });
  return (await response.json()) as HomeData;
}
