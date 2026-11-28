import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import type { AttentionItem, HomeData, HomeGroupData, HomeGroupKey } from "../api/home";
import { createQueryClient } from "../app/queryClient";
import { jsonResponse, mockApi, renderPage } from "../test-utils";
import { Home } from "./Home";

const GENERATED_AT = "2026-11-20T15:00:00Z";

function item(overrides: Partial<AttentionItem> & { id: string }): AttentionItem {
  const { id, ...rest } = overrides;
  return {
    kind: "action_due",
    urgency: "now",
    title: `Item ${id}`,
    subtitle: "Example Co · Engineer",
    entity_ref: { type: "action", id },
    entity_version: 1,
    primary_action: "complete",
    at: "2026-11-20T09:00:00Z",
    ...rest,
  };
}

function group(key: HomeGroupKey, overrides: Partial<HomeGroupData> = {}): HomeGroupData {
  return { key, items: [], total: 0, counts: {}, error_code: null, ...overrides };
}

function home(groups: Partial<Record<HomeGroupKey, Partial<HomeGroupData>>>): HomeData {
  const keys: HomeGroupKey[] = ["now", "pipeline", "decide", "review", "relationships"];
  return {
    generated_at: GENERATED_AT,
    tz: "UTC",
    groups: keys.map((key) => group(key, groups[key])),
  };
}

function serve(data: () => HomeData) {
  return mockApi((call) => (call.url.startsWith("/api/v1/home") ? jsonResponse(data()) : undefined));
}

describe("Home", () => {
  it("shows each group with its items and one primary action per item", async () => {
    serve(() =>
      home({
        now: { total: 1, items: [item({ id: "a1", title: "Send the follow-up note" })] },
        decide: {
          total: 1,
          items: [
            item({
              id: "o1",
              kind: "decision_needed",
              urgency: "later",
              title: "Example Co · Staff Engineer",
              subtitle: "Waiting for your decision",
              entity_ref: { type: "opportunity", id: "o1" },
              primary_action: "decide",
            }),
          ],
        },
        review: {
          total: 1,
          counts: { extraction: 3 },
          items: [
            item({
              id: "extraction",
              kind: "review_pending",
              urgency: "soon",
              title: "3 proposals to review",
              subtitle: "From resume extraction",
              entity_ref: { type: "review_source", id: "extraction" },
              entity_version: null,
              primary_action: "open",
            }),
          ],
        },
      }),
    );

    renderPage(<Home />);

    const now = await screen.findByRole("region", { name: /Now/ });
    expect(within(now).getByText("Send the follow-up note")).toBeInTheDocument();
    expect(within(now).getAllByRole("button")).toHaveLength(1);
    expect(within(now).getByRole("button", { name: "Complete" })).toBeInTheDocument();
    const decide = screen.getByRole("region", { name: /Decide/ });
    expect(within(decide).getByRole("link", { name: "Decide" })).toHaveAttribute(
      "href",
      "/opportunities/o1",
    );
    const review = screen.getByRole("region", { name: /Review/ });
    expect(within(review).getByRole("link", { name: "Open" })).toHaveAttribute(
      "href",
      "/review?source=extraction",
    );
    expect(within(review).getByText("3")).toBeInTheDocument();
  });

  it("collapses empty groups to one quiet line without actions", async () => {
    serve(() => home({}));

    renderPage(<Home />);

    const decide = await screen.findByRole("region", { name: "Decide" });
    expect(within(decide).getByText("No high-priority opportunities are waiting.")).toBeInTheDocument();
    expect(within(decide).queryByRole("list")).not.toBeInTheDocument();
    expect(within(decide).queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getAllByText(/Nothing|No /)).toHaveLength(5);
  });

  it("shows at most the items it was given with the total and a see-all link", async () => {
    const items = ["1", "2", "3", "4", "5"].map((id) => item({ id }));
    serve(() => home({ now: { total: 8, items } }));

    renderPage(<Home />);

    const now = await screen.findByRole("region", { name: /Now/ });
    expect(within(now).getAllByRole("listitem")).toHaveLength(5);
    expect(within(now).getByRole("heading", { name: /Now\s*8/ })).toBeInTheDocument();
    expect(within(now).getByRole("link", { name: "See all (8)" })).toHaveAttribute(
      "href",
      "/actions",
    );
  });

  it("shows an error for one failed group while the others still render", async () => {
    serve(() =>
      home({
        now: { error_code: "provider_failed" },
        review: {
          total: 1,
          counts: { chat: 2 },
          items: [
            item({
              id: "chat",
              kind: "review_pending",
              title: "2 proposals to review",
              entity_ref: { type: "review_source", id: "chat" },
              primary_action: "open",
            }),
          ],
        },
      }),
    );

    renderPage(<Home />);

    const now = await screen.findByRole("region", { name: /Now/ });
    expect(within(now).getByRole("alert")).toHaveTextContent("This section could not be loaded");
    expect(screen.getByText("2 proposals to review")).toBeInTheDocument();
  });

  it("completes an action in place and refreshes Home without a reload", async () => {
    let completed = false;
    const calls = mockApi((call) => {
      if (call.url.startsWith("/api/v1/home")) {
        return jsonResponse(
          completed
            ? home({})
            : home({ now: { total: 1, items: [item({ id: "a1", entity_version: 4 })] } }),
        );
      }
      if (call.url === "/api/v1/actions/a1/complete") {
        completed = true;
        return jsonResponse({ id: "a1" });
      }
      return undefined;
    });

    renderPage(<Home />);
    fireEvent.click(await screen.findByRole("button", { name: "Complete" }));

    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "Complete" })).not.toBeInTheDocument();
    });
    const complete = calls.find((call) => call.url === "/api/v1/actions/a1/complete");
    expect(complete?.method).toBe("POST");
    expect(JSON.parse(complete?.body as string)).toEqual({ expected_state_version: 4 });
    expect(screen.getByText("Nothing is due. You are caught up.")).toBeInTheDocument();
  });

  it("explains a failed completion in plain words and refreshes on conflict", async () => {
    let homeCalls = 0;
    mockApi((call) => {
      if (call.url.startsWith("/api/v1/home")) {
        homeCalls += 1;
        return jsonResponse(home({ now: { total: 1, items: [item({ id: "a1" })] } }));
      }
      if (call.url === "/api/v1/actions/a1/complete") {
        return jsonResponse({ error: { code: "conflict" } }, 409);
      }
      return undefined;
    });

    renderPage(<Home />);
    fireEvent.click(await screen.findByRole("button", { name: "Complete" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("This changed since you opened it");
    await waitFor(() => {
      expect(homeCalls).toBeGreaterThan(1);
    });
  });

  it("renders hostile titles as plain text", async () => {
    const hostile = '<img src=x onerror="alert(1)"><script>alert(2)</script>';
    serve(() =>
      home({
        now: {
          total: 1,
          items: [item({ id: "a1", title: hostile, subtitle: "<b>bold</b> company" })],
        },
      }),
    );

    const { container } = renderPage(<Home />);

    expect(await screen.findByText(hostile)).toBeInTheDocument();
    expect(screen.getByText("<b>bold</b> company")).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("b")).toBeNull();
  });

  it("marks overdue items and shows human-readable times, never ids or codes", async () => {
    serve(() =>
      home({
        now: {
          total: 2,
          items: [
            item({ id: "late", at: "2026-11-18T12:00:00Z" }),
            item({ id: "today", at: "2026-11-20T18:30:00Z", kind: "interview_upcoming" }),
          ],
        },
        pipeline: {
          total: 1,
          counts: { interviewing: 2, no_response: 1 },
          items: [
            item({
              id: "p1",
              kind: "stage_changed",
              urgency: "later",
              at: "2026-11-18T12:00:00Z",
              entity_ref: { type: "application", id: "p1" },
              primary_action: "open",
            }),
          ],
        },
      }),
    );

    const { container } = renderPage(<Home />);

    expect(await screen.findByText(/Overdue since/)).toHaveClass("is-overdue");
    expect(screen.getByText(/^Today, /)).not.toHaveClass("is-overdue");
    expect(screen.getByText("2 days ago")).toBeInTheDocument();
    expect(screen.getByText("Interviewing 2 · No response 1")).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/interview_upcoming|stage_changed|action_due/);
  });

  it("asks the API for the browsers time zone", async () => {
    const calls = serve(() => home({}));

    renderPage(<Home />);
    await screen.findByRole("region", { name: "Decide" });

    expect(calls[0]?.url).toMatch(/^\/api\/v1\/home\?tz=[A-Za-z_%0-9]+/);
  });

  it("refreshes after any mutation elsewhere in the app", async () => {
    let version = 0;
    mockApi((call) => {
      if (call.url.startsWith("/api/v1/home")) {
        version += 1;
        return jsonResponse(
          home({ now: { total: 1, items: [item({ id: "a1", title: `Title ${String(version)}` })] } }),
        );
      }
      if (call.url === "/api/v1/profile") {
        return jsonResponse({});
      }
      return undefined;
    });
    const client = createQueryClient();
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <Home />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Title 1")).toBeInTheDocument();

    await client
      .getMutationCache()
      .build(client, { mutationFn: () => Promise.resolve("saved") })
      .execute(undefined);

    expect(await screen.findByText("Title 2")).toBeInTheDocument();
  });
});
