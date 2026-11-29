import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ACTIONS_KEY, commandAction } from "../api/actions";
import { HOME_KEY, browserTimeZone, fetchHome } from "../api/home";
import type { AttentionItem, HomeGroupData } from "../api/home";
import { GROUP_META, isOverdue, itemKey, itemLink, whenLabel } from "./homeFormat";
import {
  humanizeWord,
  relationshipErrorMessage,
  relationshipNeedsRefresh,
} from "./relationshipMessages";

interface ItemProps {
  item: AttentionItem;
  generatedAt: string;
  tz: string;
}

function PrimaryAction({ item }: { item: AttentionItem }) {
  const client = useQueryClient();
  const complete = useMutation({
    mutationFn: () => commandAction(item.entity_ref.id, item.entity_version ?? 0, "complete"),
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: HOME_KEY }),
        client.invalidateQueries({ queryKey: ACTIONS_KEY }),
      ]),
    onError: (error) => {
      if (relationshipNeedsRefresh(error)) {
        void client.invalidateQueries({ queryKey: HOME_KEY });
      }
    },
  });

  if (item.primary_action === "complete") {
    return (
      <>
        <button
          type="button"
          className="home-action"
          disabled={complete.isPending}
          onClick={() => {
            complete.mutate();
          }}
        >
          Complete
        </button>
        {complete.isError && <p role="alert">{relationshipErrorMessage(complete.error)}</p>}
      </>
    );
  }
  return (
    <Link className="home-action" to={itemLink(item)}>
      {item.primary_action === "decide" ? "Decide" : "Open"}
    </Link>
  );
}

function HomeItem({ item, generatedAt, tz }: ItemProps) {
  const overdue = isOverdue(item, generatedAt, tz);
  return (
    <li className="home-item" data-urgency={item.urgency}>
      <div className="home-item-text">
        <span className="home-item-title">{item.title}</span>
        <span className="home-item-subtitle">{item.subtitle}</span>
        <span className={overdue ? "home-item-when is-overdue" : "home-item-when"}>
          {whenLabel(item, generatedAt, tz)}
        </span>
      </div>
      <div className="home-item-action">
        <PrimaryAction item={item} />
      </div>
    </li>
  );
}

function stageCounts(counts: Record<string, number>): string {
  return Object.entries(counts)
    .sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0]))
    .map(([stage, count]) => `${humanizeWord(stage)} ${String(count)}`)
    .join(" · ");
}

function HomeGroup({ group, generatedAt, tz }: { group: HomeGroupData; generatedAt: string; tz: string }) {
  const meta = GROUP_META[group.key];
  const countTotal = Object.values(group.counts).reduce((sum, value) => sum + value, 0);
  const empty = group.items.length === 0 && countTotal === 0 && group.error_code === null;
  const headingId = `home-${group.key}-title`;

  if (empty) {
    return (
      <section
        className={`home-group home-group-${group.key} is-empty`}
        aria-labelledby={headingId}
      >
        <h2 id={headingId}>{meta.title}</h2>
        <p className="home-quiet">{meta.empty}</p>
      </section>
    );
  }
  const shown = group.key === "review" ? countTotal : group.total;
  return (
    <section className={`home-group home-group-${group.key}`} aria-labelledby={headingId}>
      <h2 id={headingId}>
        {meta.title}
        {shown > 0 && <span className={`home-count home-count-${group.key}`}>{shown}</span>}
      </h2>
      {group.error_code !== null && (
        <p role="alert">This section could not be loaded. Reload to try again.</p>
      )}
      {group.key === "pipeline" && countTotal > 0 && (
        <p className="home-stages">{stageCounts(group.counts)}</p>
      )}
      {group.items.length > 0 && (
        <ul className="home-items">
          {group.items.map((item) => (
            <HomeItem key={itemKey(item)} item={item} generatedAt={generatedAt} tz={tz} />
          ))}
        </ul>
      )}
      {(group.items.length > 0 || group.key === "pipeline") && (
        <p className="home-see-all">
          <Link to={meta.seeAll}>See all{group.total > group.items.length ? ` (${String(group.total)})` : ""}</Link>
        </p>
      )}
    </section>
  );
}

export function Home() {
  const [tz] = useState(browserTimeZone);
  const home = useQuery({
    queryKey: [...HOME_KEY, tz],
    queryFn: ({ signal }) => fetchHome(tz, signal),
    staleTime: 0,
    refetchOnMount: "always",
  });

  return (
    <section className="home" aria-labelledby="home-title">
      <h1 id="home-title" className="visually-hidden">
        Home
      </h1>
      {home.isPending && <p role="status">Loading Home…</p>}
      {home.isError && <p role="alert">Could not load Home. Reload to try again.</p>}
      {home.isSuccess && (
        <div className="home-grid">
          {home.data.groups.map((group) => (
            <HomeGroup key={group.key} group={group} generatedAt={home.data.generated_at} tz={tz} />
          ))}
        </div>
      )}
    </section>
  );
}
