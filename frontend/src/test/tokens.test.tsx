import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { ApiToken } from "../api/types";
import { adminUser, jsonResponse, mockApi, renderApp } from "./helpers";

describe("api tokens", () => {
  it("shows a new token's plaintext exactly once and never in the list", async () => {
    const created: ApiToken = {
      id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f5aaa",
      name: "phone",
      scopes: ["*"],
      created_at: "2026-02-03T04:05:06Z",
      last_used_at: null,
      revoked_at: null,
    };
    let items: ApiToken[] = [];
    const calls = mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, { status: "ok" }),
      "GET /api-tokens": () => jsonResponse(200, { items }),
      "POST /api-tokens": () => {
        items = [created];
        return jsonResponse(201, { token: created, plaintext: "kerp_secret_plaintext_value" });
      },
    });
    const user = userEvent.setup();
    renderApp("/settings/tokens");

    expect(await screen.findByText("No tokens yet")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Name"), "phone");
    await user.click(screen.getByRole("button", { name: "Create token" }));

    const output = await screen.findByTestId("token-plaintext");
    expect(output).toHaveTextContent("kerp_secret_plaintext_value");

    const post = calls.find((c) => c.method === "POST" && c.path === "/api-tokens");
    expect(post?.body).toEqual({ name: "phone", scopes: ["*"] });
    // Never with a key: the server would have to keep the token to answer a repeat.
    expect(post?.headers.has("Idempotency-Key")).toBe(false);

    // The list refreshes and shows the token without its plaintext.
    const list = await screen.findByRole("list", { name: "Your tokens" });
    expect(within(list).getByText("phone")).toBeInTheDocument();
    expect(within(list).queryByText(/kerp_secret/)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(screen.queryByTestId("token-plaintext")).not.toBeInTheDocument());
    expect(screen.queryByText(/kerp_secret/)).not.toBeInTheDocument();
    expect(document.body.innerHTML).not.toContain("kerp_secret");
  });

  it("revokes a token after confirmation", async () => {
    const token: ApiToken = {
      id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f5abb",
      name: "laptop",
      scopes: ["*"],
      created_at: "2026-02-03T04:05:06Z",
      last_used_at: "2026-02-04T04:05:06Z",
      revoked_at: null,
    };
    let items: ApiToken[] = [token];
    const calls = mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, { status: "ok" }),
      "GET /api-tokens": () => jsonResponse(200, { items }),
      [`POST /api-tokens/${token.id}/revoke`]: () => {
        const revoked = { ...token, revoked_at: "2026-02-05T00:00:00Z" };
        items = [revoked];
        return jsonResponse(200, revoked);
      },
    });
    const user = userEvent.setup();
    renderApp("/settings/tokens");

    await user.click(await screen.findByRole("button", { name: "Revoke laptop" }));
    await user.click(screen.getByRole("button", { name: "Confirm revoke" }));

    await waitFor(() => expect(screen.getByText(/Revoked/)).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Revoke laptop" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === `/api-tokens/${token.id}/revoke`)).toBe(true);
  });

  it("makes a narrow token for an enrichment tool and says what each can do (D16)", async () => {
    const tool: ApiToken = {
      id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f5acd",
      name: "enricher",
      scopes: ["vendors:read", "vendors:suggest"],
      created_at: "2026-02-03T04:05:06Z",
      last_used_at: null,
      revoked_at: null,
    };
    const old: ApiToken = {
      ...tool,
      id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f5ace",
      name: "capture app",
      scopes: ["*"],
    };
    let items: ApiToken[] = [old];
    const calls = mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, { status: "ok" }),
      "GET /api-tokens": () => jsonResponse(200, { items }),
      "POST /api-tokens": () => {
        items = [old, tool];
        return jsonResponse(201, { token: tool, plaintext: "kerp_tool_value" });
      },
    });
    const user = userEvent.setup();
    renderApp("/settings/tokens");

    const list = await screen.findByRole("list", { name: "Your tokens" });
    expect(within(list).getByText(/Full access/)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Full access/ })).toBeChecked();
    const suggest = screen.getByRole("radio", { name: /Read and suggest vendor facts/ });
    expect(suggest).toHaveAccessibleDescription(
      /Cannot see notes, kitchens, purchases or receipts/,
    );
    await user.type(screen.getByLabelText("Name"), "enricher");
    await user.click(suggest);
    await user.click(screen.getByRole("button", { name: "Create token" }));
    await screen.findByTestId("token-plaintext");
    const post = calls.find((c) => c.method === "POST" && c.path === "/api-tokens");
    expect(post?.body).toEqual({ name: "enricher", scopes: ["vendors:read", "vendors:suggest"] });
    expect(await within(list).findByText(/Read and suggest vendor facts/)).toBeInTheDocument();
  });
});

describe("phones among the tokens", () => {
  it("says when each phone last connected, and when that was long ago (#649)", async () => {
    const daysAgo = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();
    const entry = (name: string, last: string | null, more: Partial<ApiToken> = {}): ApiToken => ({
      id: `0192a1b2-3c4d-7e5f-8a6b-${name.replace(/ /g, "").padEnd(12, "0")}`,
      name,
      scopes: ["receipts:capture"],
      created_at: daysAgo(60),
      last_used_at: last,
      revoked_at: null,
      ...more,
    });
    const items = [
      entry("near", daysAgo(6)),
      entry("far", daysAgo(8)),
      entry("new", null),
      entry("gone", daysAgo(30), { revoked_at: daysAgo(20) }),
      entry("script", daysAgo(30), { scopes: ["*"] }),
    ];
    mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, { status: "ok" }),
      "GET /api-tokens": () => jsonResponse(200, { items }),
    });
    renderApp("/settings/tokens");

    const list = await screen.findByRole("list", { name: "Your tokens" });
    const [near, far, fresh, gone, script] = within(list).getAllByRole("listitem");
    const quiet = /hasn’t connected for over a week/;
    expect(near).toHaveTextContent("Last connected");
    expect(near).not.toHaveTextContent(quiet);
    expect(far).toHaveTextContent(quiet);
    expect(fresh).toHaveTextContent("Never connected");
    expect(fresh).not.toHaveTextContent(quiet);
    expect(gone).not.toHaveTextContent(quiet);
    expect(script).toHaveTextContent("Last used");
    expect(script).not.toHaveTextContent(quiet);
  });
});

describe("recipes on a phone (21, 6E)", () => {
  it("allows them for a phone connected earlier, and takes that back", async () => {
    const phone: ApiToken = {
      id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f5acc",
      name: "Hall phone",
      scopes: ["receipts:capture"],
      created_at: "2027-01-01T04:05:06Z",
      last_used_at: null,
      revoked_at: null,
    };
    const script = { ...phone, id: phone.id.replace("acc", "add"), name: "Script", scopes: ["*"] };
    const gone = {
      ...phone,
      id: phone.id.replace("acc", "aee"),
      name: "Old phone",
      revoked_at: "2027-01-01T05:00:00Z",
    };
    let held = phone;
    let refuses = false;
    const calls = mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, { status: "ok" }),
      "GET /api-tokens": () => jsonResponse(200, { items: [held, script, gone] }),
      [`PUT /api-tokens/${phone.id}/recipes`]: () => {
        if (refuses)
          return jsonResponse(409, { error: { code: "token_revoked", message: "Revoked." } });
        const on = held.scopes.length === 1;
        held = { ...held, scopes: on ? ["kitchen:read", "receipts:capture"] : phone.scopes };
        return jsonResponse(200, held);
      },
    });
    const user = userEvent.setup();
    renderApp("/settings/tokens");

    const allow = await screen.findByRole("button", { name: "Allow recipes for Hall phone" });
    expect(screen.getAllByRole("button", { name: /recipes for/ })).toHaveLength(1);
    await user.click(allow);
    const stop = await screen.findByRole("button", { name: "Stop recipes for Hall phone" });
    expect(stop).toHaveFocus();
    expect(screen.getByText(/reach this phone when it next connects/)).toBeInTheDocument();
    expect(screen.getByText(/and carry the recipes/)).toBeInTheDocument();
    await user.click(stop);
    await screen.findByRole("button", { name: "Allow recipes for Hall phone" });
    expect(screen.getByText(/leave this phone when it next connects/)).toBeInTheDocument();
    const sent = calls.filter((c) => c.path.endsWith("/recipes")).map((c) => c.body);
    expect(sent).toEqual([{ allowed: true }, { allowed: false }]);

    refuses = true;
    await user.click(screen.getByRole("button", { name: "Allow recipes for Hall phone" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Revoked.");
  });
});
