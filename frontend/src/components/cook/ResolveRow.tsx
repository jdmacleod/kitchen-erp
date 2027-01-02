import { useState } from "react";
import { Link } from "react-router";
import { errorMessage } from "../../api/client";
import {
  decisionFromProposal,
  tierLabel,
  useAskModel,
  type ResolveDecision,
  type ResolveName,
  type ResolveProposal,
} from "../../api/recipes";
import { Badge } from "../catalog/fields";
import { Alert, Button, focusRing, tapTarget } from "../ui";
import { DecisionPicker, useNameDecision } from "./NameDecision";

const muted = "text-neutral-600 dark:text-neutral-400";
const MAX_PROPOSALS = 3;
const TITLES_SHOWN = 2;

interface RowProps {
  item: ResolveName;
  proposals: ResolveProposal[];
  modelConfigured: boolean;
  onAsked: (proposals: ResolveProposal[]) => void;
  onResolved: (decision: ResolveDecision) => void;
}

/** One recipe name with its proposals, the ingredient picker and "Not an ingredient". */
export function ResolveRow({ item, proposals, modelConfigured, onAsked, onResolved }: RowProps) {
  const rawName = item.raw_names[0] ?? item.name_norm;
  const { decide, pending, messages, choice, setChoice } = useNameDecision({
    nameNorm: item.name_norm,
    rawName,
    onResolved,
  });
  const ask = useAskModel();
  const [askedOnce, setAskedOnce] = useState(false);
  const otherSpellings = item.raw_names.slice(1);
  const titles = item.recipes.slice(0, TITLES_SHOWN);
  const more = item.recipes.length - titles.length;
  const shown = proposals.slice(0, MAX_PROPOSALS);
  const id = `resolve-${item.name_norm.replace(/[^a-z0-9]+/gi, "-")}`;

  return (
    <li
      className="flex flex-col gap-2 py-4"
      data-resolve-row={item.name_norm}
      data-testid="resolve-row"
    >
      <div className="flex flex-wrap items-baseline gap-x-2">
        <span className="font-semibold">{rawName}</span>
        {item.name_norm !== rawName.toLowerCase() ? (
          <span className={`text-xs ${muted}`}>({item.name_norm})</span>
        ) : null}
        {otherSpellings.length > 0 ? (
          <span className={`text-xs ${muted}`}>
            also written {otherSpellings.map((s) => `‘${s}’`).join(", ")}
          </span>
        ) : null}
      </div>
      <p className={`text-sm ${muted}`}>
        in {item.recipes.length} {item.recipes.length === 1 ? "recipe" : "recipes"}:{" "}
        {titles.map((r, i) => (
          <span key={r.id}>
            {i > 0 ? ", " : ""}
            <Link
              to={`/cook/recipes/${r.id}`}
              className={`${tapTarget} rounded-sm underline ${focusRing}`}
            >
              {r.title}
            </Link>
          </span>
        ))}
        {more > 0 ? ` +${more} more` : ""}
      </p>
      <div
        className="flex flex-wrap items-center gap-2"
        role="group"
        aria-label={`Proposals for ${rawName}`}
      >
        {shown.map((p) => (
          <Button
            key={`${p.tier}:${p.ingredient_id ?? p.standard_key ?? p.fdc_id ?? p.name}`}
            variant="secondary"
            data-proposal
            disabled={pending}
            className={`gap-2 ${p.tier === "model" ? "border-amber-400 dark:border-amber-600" : ""}`}
            onClick={() => decide(decisionFromProposal(item.name_norm, p))}
          >
            {p.name}
            {p.tier === "usda" && p.fdc_description ? (
              <>
                {" "}
                <span className={`text-xs ${muted}`}>{p.fdc_description}</span>
              </>
            ) : null}{" "}
            <Badge>{tierLabel(p)}</Badge>
          </Button>
        ))}
        {askedOnce && !ask.isPending && shown.length === 0 ? (
          <span className={`text-sm ${muted}`}>No suggestion</span>
        ) : null}
        {modelConfigured ? (
          <Button
            variant="ghost"
            disabled={ask.isPending || pending}
            aria-busy={ask.isPending || undefined}
            onClick={() =>
              ask.mutate(item.name_norm, {
                onSuccess: (out) => {
                  setAskedOnce(true);
                  onAsked(out.proposals);
                },
              })
            }
          >
            {ask.isPending ? "Asking…" : "Ask the model"}
          </Button>
        ) : null}
      </div>
      {ask.isError ? (
        <Alert tone="error">Couldn&apos;t ask the model: {errorMessage(ask.error)}</Alert>
      ) : null}
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-0 flex-1 basis-56">
          <DecisionPicker
            id={id}
            rawName={rawName}
            decide={decide}
            pending={pending}
            choice={choice}
            setChoice={setChoice}
          />
        </div>
        <Button variant="ghost" disabled={pending} onClick={() => decide({ ignore: true })}>
          Not an ingredient
        </Button>
      </div>
      {messages}
    </li>
  );
}
