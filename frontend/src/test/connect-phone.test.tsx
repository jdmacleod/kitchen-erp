import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { ApiToken } from "../api/types";
import { adminUser, jsonResponse, mockApi, renderApp } from "./helpers";

const made: ApiToken = {
  id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f5acc",
  name: "Hall phone",
  scopes: ["receipts:capture"],
  created_at: "2027-01-01T04:05:06Z",
  last_used_at: null,
  revoked_at: null,
};

function mount() {
  let items: ApiToken[] = [];
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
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
  return calls;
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
    expect(within(list).getByText(/Send receipts from a phone/)).toBeInTheDocument();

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

  it("says when a phone could not reach the address", async () => {
    mount();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Connect a phone" }));
    const address = screen.getByLabelText("Server address");
    await user.clear(address);
    await user.type(address, "http://localhost:8080");
    expect(screen.getByText(/A phone can't reach this address/)).toBeInTheDocument();
    await user.clear(address);
    await user.type(address, "http://kitchen.local:8080");
    expect(screen.queryByText(/A phone can't reach this address/)).not.toBeInTheDocument();
  });
});
