// Review's suggestions name the product and say why in words (spec 04, 2D; issue 590).
// Every product, store and till wording here is invented.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Suggestion } from "../api/purchases";
import { LineSuggestions } from "../components/purchases/LineSuggestions";
import { unmatchedLine } from "./purchase-fixtures";

const learned: Suggestion = {
  kind: "fuzzy",
  product_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9001",
  ignore: false,
  label: "RVRBND BRD FLR",
  score: "0.926",
  product: {
    id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9001",
    name: "Bread flour",
    brand: "Riverbend",
    pack_qty: "2.0000",
    pack_unit: "kg",
  },
};
const ignored: Suggestion = {
  kind: "fuzzy",
  product_id: null,
  ignore: true,
  label: "BAG FEE",
  score: "0.410",
};

function show(suggestions: Suggestion[], touch: boolean) {
  const onAccept = vi.fn();
  render(
    <LineSuggestions
      line={{ ...unmatchedLine, suggestions }}
      top={suggestions[0]}
      categories={[{ key: "wraps", label: "Wraps and foil", examples: "" }]}
      busy={false}
      touch={touch}
      onAccept={onAccept}
    />,
  );
  return { onAccept, items: screen.getAllByRole("listitem") };
}

describe.each([
  ["on a computer", false],
  ["on a phone", true],
])("a line's suggestions %s", (_, touch) => {
  it("names the product and its pack, and says why in words", async () => {
    const { onAccept, items } = show([learned, ignored], touch);
    expect(items[0]).toHaveTextContent("Riverbend Bread flour");
    expect(items[0]).toHaveTextContent("2 kg · Like wording you matched before");
    expect(items[1]).toHaveTextContent("Like wording you ignored before");
    // Neither the till's words, nor the kind's own name, nor the score.
    expect(screen.getByRole("list")).not.toHaveTextContent(/RVRBND|BAG FEE|fuzzy|0\.\d/);

    await userEvent.click(within(items[0]).getByRole("button"));
    expect(onAccept).toHaveBeenCalledWith(learned);
  });

  it.each<[Partial<Suggestion>, string]>([
    [{ kind: "llm" }, "Suggested by the model"],
    [{ kind: "similar" }, "Similar name"],
    [{ kind: "alias_unconfirmed" }, "The same wording, not confirmed yet"],
    [
      { kind: "code", label: "Bread flour (code 20417, other wording)" },
      "Same item code 20417, other wording",
    ],
    [
      { product_id: null, product: undefined, supply_category: "wraps" },
      "Like wording you marked before",
    ],
  ])("says why for %o", (change, why) => {
    const { items } = show([{ ...learned, ...change }], touch);
    expect(items[0]).toHaveTextContent(why);
  });
});
