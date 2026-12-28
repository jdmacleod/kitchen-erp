import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { RecipeFacets } from "../api/recipes";
import { filteredEmptyTitle, readFilters } from "../lib/recipeFilters";
import { adminUser, errorResponse, jsonResponse, mockApi, renderApp } from "./helpers";
import { cookHealth, mountedStatus, quietInbox, recipeList } from "./recipe-fixtures";

const facets: RecipeFacets = {
  tags: [
    { tag: "vegetarian", count: 3 },
    { tag: "weeknight", count: 2 },
    ...Array.from({ length: 12 }, (_, i) => ({ tag: `spare-${i}`, count: 1 })),
  ],
  folders: [
    { path: "mains", count: 3 },
    { path: "mains/pasta", count: 2 },
    { path: "mains/pasta/baked", count: 1 },
    { path: "soups", count: 1 },
  ],
};

async function open(path: string, found: () => Response = () => jsonResponse(200, facets)) {
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, cookHealth),
    "GET /inbox": () => jsonResponse(200, quietInbox),
    "GET /recipes/status": () => jsonResponse(200, mountedStatus),
    "GET /recipes/facets": found,
    "GET /recipes": () => jsonResponse(200, { items: recipeList }),
  });
  renderApp(path);
  await screen.findAllByTestId("recipe-row");
  const last = () =>
    calls.filter((c) => /^\/recipes(\?|$)/.test(c.path)).at(-1)?.query ?? new URLSearchParams();
  return { last, user: userEvent.setup() };
}
const names = (group: HTMLElement) =>
  within(group)
    .getAllByRole("button")
    .map((b) => b.getAttribute("aria-label") ?? b.textContent);

describe("the recipes list by folder and tag (UI-7.3a)", () => {
  it("walks down the folders one level at a time and back up the trail", async () => {
    const { last, user } = await open("/cook/recipes");
    const folder = await screen.findByRole("group", { name: "Folder" });
    expect(names(folder)).toEqual(["mains, 3 recipes", "soups, 1 recipe"]);

    await user.click(within(folder).getByRole("button", { name: /^mains/ }));
    await waitFor(() => expect(last().get("folder")).toBe("mains"));
    expect(names(folder)).toEqual(["All folders", "pasta, 2 recipes"]);
    // The chip pressed is gone; focus is kept beside where it was.
    expect(folder).toHaveFocus();

    await user.click(within(folder).getByRole("button", { name: /^pasta/ }));
    await waitFor(() => expect(last().get("folder")).toBe("mains/pasta"));
    expect(within(folder).getByText("pasta")).toHaveAttribute("aria-current", "true");

    await user.click(within(folder).getByRole("button", { name: "mains" }));
    await waitFor(() => expect(last().get("folder")).toBe("mains"));
    await user.click(within(folder).getByRole("button", { name: "All folders" }));
    await waitFor(() => expect(last().get("folder")).toBeNull());
  });

  it("asks for every chosen tag, marks them in neutral, and takes one off again", async () => {
    const { last, user } = await open("/cook/recipes?tag=vegetarian&folder=mains");
    const tags = await screen.findByRole("group", { name: "Tags" });
    const veg = await within(tags).findByRole("button", { name: /^vegetarian/ });
    expect(veg).toHaveAttribute("aria-pressed", "true");
    expect(veg.className).not.toMatch(/bg-blue|border-blue|text-blue-[0-9]+ /);

    await user.click(within(tags).getByRole("button", { name: /^weeknight/ }));
    await waitFor(() => expect(last().getAll("tag")).toEqual(["vegetarian", "weeknight"]));
    expect(last().get("folder")).toBe("mains");
    await user.click(veg);
    await waitFor(() => expect(last().getAll("tag")).toEqual(["weeknight"]));
  });

  it("shows the most used tags, then all of them, and always a chosen one", async () => {
    const { user } = await open("/cook/recipes?tag=spare-11&tag=retired");
    const tags = await screen.findByRole("group", { name: "Tags" });
    const all = await within(tags).findByRole("button", { name: "All 14 tags" });
    expect(within(tags).queryByRole("button", { name: /^spare-10,/ })).not.toBeInTheDocument();
    for (const name of [/^spare-11,/, /^retired/])
      expect(within(tags).getByRole("button", { name })).toHaveAttribute("aria-pressed", "true");
    await user.click(all);
    expect(within(tags).getByRole("button", { name: /^spare-10,/ })).toBeInTheDocument();
    expect(within(tags).getByRole("button", { name: "Fewer tags" })).toBeInTheDocument();
  });

  it("leaves both rows out when no recipe has a folder or a tag", async () => {
    await open("/cook/recipes", () => jsonResponse(200, { tags: [], folders: [] }));
    expect(screen.queryByRole("group", { name: "Folder" })).not.toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Tags" })).not.toBeInTheDocument();
  });

  it("says when the choices can't load, and still lists recipes and drops a filter", async () => {
    let failing = true;
    const { last, user } = await open("/cook/recipes?tag=quick", () =>
      failing ? errorResponse(500, "db_down", "The database is away.") : jsonResponse(200, facets),
    );
    const said = await screen.findByText(/Couldn't load the folders and tags/);
    await user.click(screen.getByRole("button", { name: /^quick/ }));
    await waitFor(() => expect(last().getAll("tag")).toEqual([]));

    failing = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("group", { name: "Folder" })).toBeInTheDocument();
    expect(said).not.toBeInTheDocument();
  });

  it("says in words what was filtered", () => {
    const read = (query: string) => filteredEmptyTitle(readFilters(new URLSearchParams(query)));
    expect(read("q=soup&tag=quick&tag=vegetarian&tag=quick&folder=/mains/&status=missing")).toBe(
      "No recipes match ‘soup’ tagged quick and vegetarian in mains that are missing",
    );
  });
});
