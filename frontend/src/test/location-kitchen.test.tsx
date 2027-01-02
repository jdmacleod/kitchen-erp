// A location card says when no kitchen is set, and leads to the field that sets one (#660).
// Every store and id here is invented.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { VendorLocation } from "../api/geo";
import { chainLocation, chainVendor, chainVendorId, homeBase } from "./geo-fixtures";
import { adminUser, jsonResponse, mockApi, renderApp } from "./helpers";

vi.mock("maplibre-gl", () => import("./maplibre-stub"));

const action = { name: `Set kitchen for ${chainLocation.name}` };

function open(homeBaseId: string | null, kitchens = [homeBase]) {
  let location: VendorLocation = { ...chainLocation, home_base_id: homeBaseId };
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /home-bases": () => jsonResponse(200, { items: kitchens }),
    [`GET /vendors/${chainVendorId}`]: () => jsonResponse(200, chainVendor),
    "GET /vendor-locations": () => jsonResponse(200, { items: [location] }),
    [`PATCH /vendor-locations/${chainLocation.id}`]: (call) => {
      location = { ...location, ...(call.body as Partial<VendorLocation>) };
      return jsonResponse(200, location);
    },
  });
  renderApp(`/catalog/vendors/${chainVendorId}`);
  return calls;
}

describe("a location's kitchen", () => {
  it("says when none is set, and sets one from there", async () => {
    const calls = open(null);
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", action));
    const field = screen.getByLabelText("Kitchen");
    expect(field).toHaveFocus();
    expect(field).toHaveAccessibleDescription("Cleared means no default kitchen.");

    await user.selectOptions(field, homeBase.name);
    await user.click(screen.getByRole("button", { name: "Save location" }));

    expect(await screen.findByText(new RegExp(`from ${homeBase.name}`))).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("No kitchen set")).not.toBeInTheDocument());
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ home_base_id: homeBase.id });
  });

  it("leads to the field when the form is already open", async () => {
    open(null);
    const user = userEvent.setup();
    await screen.findByRole("button", action);
    await user.click(screen.getByRole("button", { name: `Edit ${chainLocation.name}` }));
    await user.click(screen.getByRole("button", action));
    const form = screen.getByRole("form", { name: `Edit location ${chainLocation.name}` });
    expect(within(form).getByLabelText("Kitchen")).toHaveFocus();
  });

  it("says nothing more when one is set", async () => {
    open(homeBase.id);
    expect(await screen.findByText(new RegExp(`from ${homeBase.name}`))).toBeInTheDocument();
    expect(screen.queryByText("No kitchen set")).not.toBeInTheDocument();
  });

  it("says nothing while the household has no kitchens", async () => {
    open(null, []);
    await screen.findByRole("button", { name: `Edit ${chainLocation.name}` });
    expect(screen.queryByText("No kitchen set")).not.toBeInTheDocument();
  });
});
