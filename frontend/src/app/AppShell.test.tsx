import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { jsonResponse, mockApi } from "../test-utils";
import { AppShell } from "./AppShell";

const BUDGET = {
  spent_usd: "0.500000",
  cap_usd: "1.00",
  remaining_usd: "0.500000",
  resets_at: "2026-10-03T00:00:00Z",
};

function renderShell() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/review"]}>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="review" element={<p>Review page</p>} />
          </Route>
          <Route path="sign-in" element={<p>Signed out page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("AppShell", () => {
  it("links to every signed-in section", () => {
    mockApi((call) => (call.url === "/api/v1/llm/budget" ? jsonResponse(BUDGET) : undefined));

    renderShell();

    const links = within(screen.getByRole("navigation", { name: "Main" }))
      .getAllByRole("link")
      .map((link) => [link.textContent, link.getAttribute("href")]);
    expect(links).toEqual([
      ["Home", "/"],
      ["Opportunities", "/opportunities"],
      ["Applications", "/applications"],
      ["Actions", "/actions"],
      ["Contacts", "/contacts"],
      ["Companies", "/companies"],
      ["Review", "/review"],
      ["Skills", "/skills"],
      ["Evidence", "/claims"],
      ["Resumes", "/resumes"],
      ["Lanes", "/lanes"],
      ["Profile", "/profile"],
      ["Rules", "/rules"],
      ["Settings", "/settings"],
    ]);
    expect(screen.getByText("Review page")).toBeInTheDocument();
  });

  it("shows the AI budget indicator in the shell", async () => {
    mockApi((call) => (call.url === "/api/v1/llm/budget" ? jsonResponse(BUDGET) : undefined));

    renderShell();

    expect(await screen.findByText(/\$0\.50 of \$1\.00 spent today/)).toBeInTheDocument();
    expect(screen.getByLabelText("AI budget used today")).toBeInTheDocument();
  });

  it("signs out and returns to the sign-in page", async () => {
    const calls = mockApi((call) => {
      if (call.url === "/api/v1/llm/budget") {
        return jsonResponse(BUDGET);
      }
      if (call.url === "/api/v1/auth/logout") {
        return new Response(null, { status: 204 });
      }
      return undefined;
    });

    renderShell();
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));

    await waitFor(() => {
      expect(screen.getByText("Signed out page")).toBeInTheDocument();
    });
    expect(calls.some((call) => call.method === "POST" && call.url === "/api/v1/auth/logout")).toBe(
      true,
    );
  });
});
