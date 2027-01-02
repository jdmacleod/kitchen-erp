import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApiToken } from "../api/types";
import { adminUser, jsonResponse, mockApi, renderApp } from "./helpers";

const made: ApiToken = {
  id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f5acc",
  name: "Hall phone",
  scopes: ["kitchen:read", "receipts:capture"],
  created_at: "2027-01-01T04:05:06Z",
  last_used_at: null,
  revoked_at: null,
};

function mount(serverAddress?: string) {
  let items: ApiToken[] = [];
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok", server_address: serverAddress }),
    "GET /api-tokens": () => jsonResponse(200, { items }),
    "POST /capture/phones": () => {
      items = [made];
      return jsonResponse(201, {
        token: made,
        address: "http://kitchen.local:8080",
        code: ["10", "01"],
      });
    },
    [`POST /api-tokens/${made.id}/revoke`]: () => {
      items = [{ ...made, revoked_at: "2027-01-01T05:00:00Z" }];
      return jsonResponse(200, items[0]);
    },
  });
  renderApp("/settings/tokens");
  const phoneCalls = () => {
    items = [{ ...made, last_used_at: "2027-01-01T04:06:00Z" }];
  };
  return Object.assign(calls, { phoneCalls });
}

async function connect(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: "Connect a phone" }));
  await user.type(screen.getByLabelText("Phone"), "Hall phone");
  const address = screen.getByLabelText("Server address");
  await user.clear(address);
  await user.type(address, "http://kitchen.local:8080");
  await user.click(screen.getByRole("button", { name: "Show the code" }));
  return screen.findByRole("img", { name: "Connection code for Hall phone" });
}

describe("connect a phone (19, 6A)", () => {
  afterEach(() => vi.useRealTimers());

  it("shows the code once, and lists the phone with the other tokens", async () => {
    const calls = mount();
    const user = userEvent.setup();
    const code = await connect(user);
    expect(calls.find((c) => c.path === "/capture/phones")?.body).toEqual({
      name: "Hall phone",
      address: "http://kitchen.local:8080",
    });
    // Each dark square, inside a border of four.
    expect(code).toHaveAttribute("viewBox", "0 0 10 10");
    expect(code.querySelector("path")).toHaveAttribute("d", "M4 4h1v1h-1zM5 5h1v1h-1z");
    expect(screen.getByRole("heading", { name: /Scan this with/ })).toHaveFocus();

    const list = await screen.findByRole("list", { name: "Your tokens" });
    expect(
      within(list).getByText(/Send receipts from a phone, and carry the recipes/),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByRole("img", { name: /Connection code/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Connect a phone" }));
    expect(screen.getByLabelText("Phone")).toHaveValue("");
  });

  it("takes the code away when the phone is revoked", async () => {
    mount();
    const user = userEvent.setup();
    await connect(user);
    await user.click(await screen.findByRole("button", { name: "Revoke Hall phone" }));
    await user.click(screen.getByRole("button", { name: "Confirm revoke" }));
    await waitFor(() =>
      expect(screen.queryByRole("img", { name: /Connection code/ })).not.toBeInTheDocument(),
    );
  });

  it("asks before discarding what was typed", async () => {
    mount();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Connect a phone" }));
    await user.type(screen.getByLabelText("Phone"), "Hall phone");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByText(/Discard this phone\?/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Discard" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Connect a phone" })).toHaveFocus();
  });

  // The tests' own page is at localhost, as the computer that runs the server often is.
  it("offers the server's network address when opened at localhost", async () => {
    mount("http://192.168.1.20:8080");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Connect a phone" }));
    await waitFor(() =>
      expect(screen.getByLabelText("Server address")).toHaveValue("http://192.168.1.20:8080"),
    );
  });

  it("asks for the address when nothing knows it", async () => {
    mount();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Connect a phone" }));
    expect(screen.getByLabelText("Server address")).toHaveValue("");
  });

  it.each(["http://localhost:8080", "http://app.localhost:8080"])(
    "makes no code for %s, which means the phone itself",
    async (own) => {
      const calls = mount("http://192.168.1.20:8080");
      const user = userEvent.setup();
      await user.click(await screen.findByRole("button", { name: "Connect a phone" }));
      await user.type(screen.getByLabelText("Phone"), "Hall phone");
      const address = screen.getByLabelText("Server address");
      await user.clear(address);
      await user.type(address, own);
      expect(screen.getByText(/means the phone itself/)).toHaveTextContent(
        "Use http://192.168.1.20:8080.",
      );
      await user.click(screen.getByRole("button", { name: "Show the code" }));
      expect(calls.some((c) => c.path === "/capture/phones")).toBe(false);
      await user.clear(address);
      await user.type(address, "http://kitchen.local:8080");
      expect(screen.queryByText(/means the phone itself/)).not.toBeInTheDocument();
    },
  );

  it("says what to check until the phone connects, then that it has", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const calls = mount();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await connect(user);
    expect(screen.getByText("Waiting for the phone…")).toBeInTheDocument();
    expect(screen.getByText(/in Safari on the phone/)).toHaveTextContent(
      "http://kitchen.local:8080",
    );
    calls.phoneCalls();
    await vi.advanceTimersByTimeAsync(3_500);
    expect(await screen.findByText("“Hall phone” is connected.")).toBeInTheDocument();
    expect(screen.queryByText(/in Safari on the phone/)).not.toBeInTheDocument();
  });
});

describe("the System page", () => {
  it.each(["http://192.168.1.20:8080", undefined])("shows the address %s", async (address) => {
    mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, { status: "ok", checks: {}, server_address: address }),
    });
    renderApp("/settings/system");
    await waitFor(() => expect(screen.getAllByText("ok").length).toBeGreaterThan(0));
    expect(screen.queryAllByText(/On your home network/)).toHaveLength(address ? 1 : 0);
  });
});
