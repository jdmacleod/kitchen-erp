import type { Purchase } from "../../api/purchases";
import { isSetAside } from "../../api/supplies";

/** What a commit's notice says, and how many of its lines still wait in To identify. */
export function commitWords(
  purchase: Purchase,
  committed: Purchase,
): { message: string; waiting: number } {
  // Only the prices this commit made. A recommit keeps the observations of
  // lines that did not change, and those were in the price book already.
  const before = new Set(purchase.lines.map((l) => l.observation_id).filter(Boolean));
  const n = committed.lines.filter((l) => l.observation_id && !before.has(l.observation_id)).length;
  // Lines with no product emit no price: they wait in To identify, and on a
  // household's first receipts that is every line. "Already in the price
  // book" was said then, when nothing had been added at all.
  const waiting = committed.lines.filter(
    (l) => l.line_kind === "item" && !l.product && !isSetAside(l),
  ).length;
  const lines = `${waiting} ${waiting === 1 ? "line waits" : "lines wait"} in To identify`;
  const priced = committed.lines.some((l) => l.observation_id);
  const message =
    n > 0
      ? `Committed. ${n} ${n === 1 ? "price" : "prices"} added to the price book.${waiting > 0 ? ` ${lines}.` : ""}`
      : !priced && waiting > 0
        ? `Committed. No prices yet: ${lines}, and each one's price is added once it's named.`
        : `Committed. Its prices were already in the price book.${waiting > 0 ? ` ${lines}.` : ""}`;
  // Lines, here or on earlier receipts, whose wording was learned meanwhile (issue 589).
  const also = committed.also_matched ?? 0;
  const matched = also > 0 ? ` Also matched ${also} waiting ${also === 1 ? "line" : "lines"}.` : "";
  return { message: message + matched, waiting };
}
