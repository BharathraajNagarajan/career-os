import type { AttentionItem, HomeGroupKey } from "../api/home";

export interface GroupMeta {
  title: string;
  empty: string;
  seeAll: string;
}

export const GROUP_META: Record<HomeGroupKey, GroupMeta> = {
  now: { title: "Now", empty: "Nothing is due. You are caught up.", seeAll: "/actions" },
  pipeline: {
    title: "Pipeline",
    empty: "No active applications yet.",
    seeAll: "/applications",
  },
  decide: {
    title: "Decide",
    empty: "No high-priority opportunities are waiting.",
    seeAll: "/opportunities",
  },
  review: { title: "Review", empty: "Nothing is waiting for review.", seeAll: "/review" },
  relationships: {
    title: "Relationships",
    empty: "No follow-ups or new replies.",
    seeAll: "/contacts",
  },
};

const DUE_KINDS = new Set(["action_due", "interview_upcoming", "follow_up_due"]);
const DAY_MS = 24 * 60 * 60 * 1000;

export function itemLink(item: AttentionItem): string {
  const { type, id } = item.entity_ref;
  switch (type) {
    case "opportunity":
      return `/opportunities/${id}`;
    case "contact":
      return `/contacts/${id}`;
    case "review_source":
      return `/review?source=${encodeURIComponent(id)}`;
    case "application":
      return "/applications";
    default:
      return "/actions";
  }
}

export function itemKey(item: AttentionItem): string {
  return `${item.entity_ref.type}:${item.entity_ref.id}`;
}

function localDay(moment: Date, tz: string): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: tz }).format(moment);
}

function dayNumber(moment: Date, tz: string): number {
  return Math.floor(Date.parse(`${localDay(moment, tz)}T00:00:00Z`) / DAY_MS);
}

function shortDate(moment: Date, tz: string): string {
  return new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    timeZone: tz,
  }).format(moment);
}

function shortTime(moment: Date, tz: string): string {
  return new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
    timeZone: tz,
  }).format(moment);
}

export function isOverdue(item: AttentionItem, generatedAt: string, tz: string): boolean {
  return (
    DUE_KINDS.has(item.kind) &&
    dayNumber(new Date(item.at), tz) < dayNumber(new Date(generatedAt), tz)
  );
}

export function whenLabel(item: AttentionItem, generatedAt: string, tz: string): string {
  const at = new Date(item.at);
  const days = dayNumber(new Date(generatedAt), tz) - dayNumber(at, tz);
  if (DUE_KINDS.has(item.kind)) {
    if (days > 0) {
      return `Overdue since ${shortDate(at, tz)}`;
    }
    return days === 0
      ? `Today, ${shortTime(at, tz)}`
      : `${shortDate(at, tz)}, ${shortTime(at, tz)}`;
  }
  if (days <= 0) {
    return "Today";
  }
  return days === 1 ? "Yesterday" : `${String(days)} days ago`;
}
