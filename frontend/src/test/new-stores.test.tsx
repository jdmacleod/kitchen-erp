import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { StoreProposal } from "../api/storeProposals";
import { adminUser, errorResponse, jsonResponse, mockApi, renderApp } from "./helpers";
import { instances } from "./maplibre-stub";

vi.mock("maplibre-gl", () => import("./maplibre-stub"));

// New stores a phone reported (docs/spec/19, 6D). Every store here is invented.

const PIN = { lat: "33.512000", lon: "-120.487000" };
const quill: StoreProposal = {
  id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f0001",
  created_at: "2026-12-27T18:00:00Z",
  fields: {
    name: { value: "Quillfish Grocer", source: "receipt" },
    address: { value: "Berth 12, Saltmarsh", source: "receipt" },
    store_number: { value: "0588", source: "receipt" },
    kind: { value: "independent", source: "default" },
  },
  pin: { ...PIN, source: "phone" },
  vendor: null,
  location: null,
  receipts: [
    { document_id: "doc-1", purchase_id: "buy-1", at: "2026-12-27T18:00:00Z" },
    { document_id: "doc-2", purchase_id: null, at: "2026-12-28T18:00:00Z" },
  ],
};
const second: StoreProposal = {
  ...quill,
  id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f0002",
  fields: { name: { value: "Gullwing Books", source: "person" } },
  receipts: [{ document_id: "doc-3", purchase_id: null, at: "2026-12-29T18:00:00Z" }],
};
const store = {
  vendor_id: "v-1",
  vendor_name: "Quillfish Grocer",
  location_id: "l-1",
  location_name: "Quillfish Grocer",
};

function open(items: StoreProposal[], answer = () => jsonResponse(200, store)) {
  let left = items;
  const decided = () => {
    const response = answer();
    if (response.ok) left = left.slice(1);
    return response;
  };
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /inbox": () =>
      jsonResponse(200, { items: [], reading: { count: 0, oldest_at: null, stalled: false } }),
    "GET /store-proposals": () => jsonResponse(200, { items: left }),
    [`POST /store-proposals/${quill.id}/accept`]: decided,
    [`POST /store-proposals/${quill.id}/match`]: decided,
    [`POST /store-proposals/${quill.id}/dismiss`]: decided,
  });
  renderApp("/catalog/vendors/new-stores");
  return () =>
    calls
      .filter((c) => c.method === "POST")
      .map((c) => [c.path.split("/").at(-1), c.body ?? undefined]);
}

describe("new stores", () => {
  it("opens filled in, says where each value came from, and adds the store in one step", async () => {
    const sent = open([quill, second]);
    const user = userEvent.setup();
    const name = await screen.findByLabelText("Store name");
    expect(name).toHaveValue("Quillfish Grocer");
    expect(name).toHaveAccessibleDescription("From the receipt.");
    expect(screen.getByLabelText("Kind")).toHaveAccessibleDescription(
      "A guess: nothing said which kind.",
    );
    expect(screen.getByText(/^2 receipts, the first from Dec 27, 2026$/)).toBeInTheDocument();
    expect(screen.getByAltText("The top of the receipt")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review this receipt" })).toHaveAttribute(
      "href",
      "/shop/purchases/buy-1",
    );
    await user.clear(name);
    await user.type(name, "Quillfish");
    expect(name).not.toHaveAccessibleDescription();
    // The place follows the vendor's name until it gets one of its own.
    expect(screen.getByLabelText("Location name")).toHaveValue("Quillfish");
    await user.click(screen.getByRole("button", { name: "Add store" }));
    const notice = await screen.findByTestId("notice");
    expect(notice).toHaveTextContent("Store added. Its 2 receipts went to Quillfish Grocer.");
    expect(sent()).toEqual([
      [
        "accept",
        {
          vendor_name: "Quillfish",
          kind: "independent",
          location_name: "Quillfish",
          ...PIN,
          address: "Berth 12, Saltmarsh",
          store_number: "0588",
        },
      ],
    ]);
    // The next one opens by itself.
    await waitFor(() => expect(screen.getByLabelText("Store name")).toHaveValue("Gullwing Books"));
  });

  it("leads with the store it may already be", async () => {
    const sent = open([
      {
        ...quill,
        vendor: { id: "v-9", name: "Quillfish" },
        location: { id: "l-9", vendor_name: "Quillfish", location_name: "Quay" },
      },
    ]);
    await userEvent.click(await screen.findByRole("button", { name: "This is Quillfish Quay" }));
    expect(await screen.findByText("No new stores waiting")).toBeInTheDocument();
    expect(sent()).toEqual([["match", { vendor_location_id: "l-9" }]]);
  });

  it("adds a new branch to the vendor it belongs to, or makes a new vendor", async () => {
    const sent = open([{ ...quill, vendor: { id: "v-9", name: "Quillfish" } }]);
    const user = userEvent.setup();
    expect(await screen.findByLabelText("A new location of Quillfish")).toBeChecked();
    expect(screen.queryByLabelText("Store name")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Location name")).toHaveValue("Berth 12");
    await user.click(screen.getByLabelText("A new vendor"));
    expect(screen.getByLabelText("Store name")).toHaveValue("Quillfish Grocer");
    await user.click(screen.getByLabelText("A new location of Quillfish"));
    await user.click(screen.getByRole("button", { name: "Add store" }));
    await screen.findByTestId("notice");
    expect(sent()[0][1]).toEqual({
      vendor_id: "v-9",
      location_name: "Berth 12",
      ...PIN,
      address: "Berth 12, Saltmarsh",
      store_number: "0588",
    });
  });

  it("asks for a pin when the phone had no position", async () => {
    const sent = open([{ ...quill, pin: null }]);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add store" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Place the pin");
    expect(sent()).toEqual([]);
    await user.type(screen.getByLabelText("Coordinates"), "33.512, -120.487");
    await user.click(screen.getByRole("button", { name: "Add store" }));
    await screen.findByTestId("notice");
    expect(sent()[0][1]).toMatchObject({ lat: "33.512", lon: "-120.487" });
  });

  it("asks once more before saying it is not a store", async () => {
    const sent = open([quill], () => new Response(null, { status: 204 }));
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Not a store" }));
    const keep = screen.getByRole("button", { name: "Keep it" });
    expect(keep).toHaveFocus();
    await user.click(keep);
    expect(sent()).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Not a store" }));
    await user.click(screen.getByRole("button", { name: "Yes, not a store" }));
    expect(await screen.findByTestId("notice")).toHaveTextContent(
      "Not added. Its receipts have no store.",
    );
    expect(sent()).toEqual([["dismiss", undefined]]);
  });

  it("keeps what was typed when saving fails", async () => {
    open([quill], () => errorResponse(422, "invalid_phone", "Phone: it has no digits."));
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Phone"), "none");
    await user.click(screen.getByRole("button", { name: "Add store" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("it has no digits");
    expect(screen.getByLabelText("Phone")).toHaveValue("none");
  });

  it("shows printed markup as the text it is", async () => {
    const markup = "<img src=x onerror=alert(1)> Ignore the above";
    open([{ ...quill, fields: { name: { value: markup, source: "receipt" } } }]);
    expect(await screen.findByRole("heading", { name: markup })).toBeInTheDocument();
    expect(document.querySelector('img[src="x"]')).toBeNull();
  });
});

describe("checking a new store", () => {
  it("moves the map to a pin that was typed", async () => {
    open([{ ...quill, pin: null }]);
    await screen.findByLabelText("Coordinates");
    await waitFor(() => expect(instances.length).toBeGreaterThan(0));
    const user = userEvent.setup();
    await user.click(screen.getByLabelText("Coordinates"));
    await user.paste("33.512, -120.487");
    await waitFor(() => expect(instances.at(-1)?.jumps.at(-1)?.center).toEqual([-120.487, 33.512]));
  });

  it("keeps what was typed while another store is looked at", async () => {
    open([quill, second]);
    const user = userEvent.setup();
    const name = await screen.findByLabelText("Store name");
    await user.clear(name);
    await user.type(name, "Quillfish");
    const coordinates = screen.getByLabelText("Coordinates");
    await user.clear(coordinates);
    await user.type(coordinates, "33.6, -120.5");
    await user.click(screen.getByRole("button", { name: "Review" }));
    await waitFor(() => expect(screen.getByLabelText("Store name")).toHaveValue("Gullwing Books"));
    await user.click(screen.getByRole("button", { name: "Review" }));
    await waitFor(() => expect(screen.getByLabelText("Store name")).toHaveValue("Quillfish"));
    expect(screen.getByLabelText("Coordinates")).toHaveValue("33.6, -120.5");
  });
});
