import { useRef, useState, type FormEvent } from "react";
import type { ConnectedPhone } from "../../api/capture";
import { errorMessage } from "../../api/client";
import { useCreateToken, usePhoneRecipes, useRevokeToken, useTokens } from "../../api/queries";
import type { ApiToken } from "../../api/types";
import type { FocusOnClose } from "../../components/Dialog";
import { ConnectPhoneDrawer, PhoneCode } from "../../components/settings/ConnectPhone";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  Field,
  focusRing,
  PageHeader,
  sectionHeading,
} from "../../components/ui";
import { formatDateTime } from "../../lib/format";
import { usePageTitle } from "../../lib/usePageTitle";

/**
 * What a token may do, as three named choices (spec 03 §1F, design D16). A
 * scoped token is refused everywhere except the routes its scope names.
 */
export const TOKEN_ACCESS = [
  {
    value: "full",
    scopes: ["*"],
    label: "Full access",
    hint: "Everything you can do. For your own scripts.",
  },
  {
    value: "read",
    scopes: ["vendors:read"],
    label: "Read the public vendor list",
    hint: "Only the public vendor export.",
  },
  {
    value: "suggest",
    scopes: ["vendors:read", "vendors:suggest"],
    label: "Read and suggest vendor facts",
    hint: "For an enrichment tool. Suggestions wait for your review. Cannot see notes, kitchens, purchases or receipts.",
  },
  {
    value: "products",
    scopes: ["products:read", "products:suggest"],
    label: "Products lookup helper",
    hint: "For the kitchen-erp-products helper (2N). It reads only the lookup queue and posts answers, which wait for your review.",
  },
] as const;
type Access = (typeof TOKEN_ACCESS)[number]["value"];

/** A phone's token is made by "Connect a phone", so these are not among the choices. */
const RECIPES_SCOPE = "kitchen:read";
const PHONE_ACCESS = [
  { scopes: ["receipts:capture"], label: "Send receipts from a phone" },
  {
    scopes: [RECIPES_SCOPE, "receipts:capture"],
    label: "Send receipts from a phone, and carry the recipes",
  },
];

const isPhone = (token: ApiToken) => token.scopes.includes("receipts:capture");

/** A phone that nobody scans with is quiet too, so this informs and doesn't warn. */
const QUIET_AFTER_MS = 7 * 24 * 60 * 60 * 1000;

/** Since a phone last connected, and not one whose access is gone. */
function isQuiet(token: ApiToken, now: number = Date.now()): boolean {
  if (!isPhone(token) || token.revoked_at || !token.last_used_at) return false;
  return now - new Date(token.last_used_at).getTime() > QUIET_AFTER_MS;
}

/** A token's access in the same words as the choice that made it. */
export function accessLabel(scopes: string[]): string {
  const key = [...scopes].sort().join(" ");
  return (
    [...TOKEN_ACCESS, ...PHONE_ACCESS].find((a) => [...a.scopes].sort().join(" ") === key)?.label ??
    scopes.join(", ")
  );
}

interface Reveal {
  id: string;
  name: string;
  plaintext: string;
}

export function TokensPage() {
  usePageTitle("API tokens");
  const tokens = useTokens();
  // The plaintext lives only here, in component state, and only until dismissed.
  const [reveal, setReveal] = useState<Reveal | null>(null);
  // So does the code that holds a phone's.
  const [phone, setPhone] = useState<ConnectedPhone | null>(null);
  const [connecting, setConnecting] = useState(false);
  const returnFocus = useRef<FocusOnClose>(true);

  return (
    <>
      <PageHeader
        title="API tokens"
        description="Keys for apps that capture prices and receipts on your behalf."
      >
        <Button
          variant="secondary"
          onClick={() => {
            returnFocus.current = true;
            setConnecting(true);
          }}
        >
          Connect a phone
        </Button>
      </PageHeader>
      <div className="flex flex-col gap-6">
        {reveal ? <NewTokenPanel reveal={reveal} onDismiss={() => setReveal(null)} /> : null}

        {phone ? (
          <PhoneCode key={phone.token.id} phone={phone} onDone={() => setPhone(null)} />
        ) : null}
        {connecting ? (
          <ConnectPhoneDrawer
            returnFocus={returnFocus}
            onClose={() => setConnecting(false)}
            onConnected={(made) => {
              returnFocus.current = "caller";
              setPhone(made);
              setConnecting(false);
            }}
          />
        ) : null}

        <CreateTokenForm onCreated={setReveal} />

        <Card>
          <h2 className={`${sectionHeading} mb-3`}>Your tokens</h2>
          {tokens.isPending ? (
            <p role="status" className="text-sm text-neutral-600 dark:text-neutral-400">
              Loading…
            </p>
          ) : tokens.isError ? (
            <Alert tone="error">{errorMessage(tokens.error)}</Alert>
          ) : tokens.data.length === 0 ? (
            <EmptyState title="No tokens yet" />
          ) : (
            <ul
              aria-label="Your tokens"
              className="divide-y divide-neutral-200 dark:divide-neutral-800"
            >
              {tokens.data.map((t) => (
                <TokenRow
                  key={t.id}
                  token={t}
                  // A revoked key is useless; leaving it on screen invited copying it.
                  onRevoked={() => {
                    setReveal((r) => (r?.id === t.id ? null : r));
                    setPhone((p) => (p?.token.id === t.id ? null : p));
                  }}
                />
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}

/** Hands the new token to the page, which shows it once; null clears the last one. */
function CreateTokenForm({ onCreated }: { onCreated: (reveal: Reveal | null) => void }) {
  const create = useCreateToken();
  const [name, setName] = useState("");
  const [access, setAccess] = useState<Access>("full");

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onCreated(null);
    const scopes = [...(TOKEN_ACCESS.find((a) => a.value === access)?.scopes ?? ["*"])];
    create.mutate(
      { name: name.trim(), scopes },
      {
        onSuccess: (result) => {
          setName("");
          setAccess("full");
          onCreated({ id: result.token.id, name: result.token.name, plaintext: result.plaintext });
        },
      },
    );
  };

  return (
    <Card>
      <form
        onSubmit={onSubmit}
        className="flex flex-col gap-4"
        aria-labelledby="create-token-heading"
      >
        <h2 id="create-token-heading" className={sectionHeading}>
          Create a token
        </h2>
        {create.isError ? <Alert tone="error">{errorMessage(create.error)}</Alert> : null}
        <Field
          id="new-token-name"
          label="Name"
          type="text"
          autoComplete="off"
          required
          value={name}
          onChange={(e) => setName(e.target.value)}
          hint="Something that tells you which device or script uses it."
        />
        <fieldset className="flex flex-col gap-1">
          <legend className="mb-1 text-sm font-medium">What it can do</legend>
          {TOKEN_ACCESS.map((a) => (
            <label
              key={a.value}
              className="flex min-h-11 items-start gap-2 py-1 text-sm lg:min-h-10"
            >
              <input
                type="radio"
                name="new-token-access"
                value={a.value}
                checked={access === a.value}
                onChange={() => setAccess(a.value)}
                aria-describedby={`token-access-${a.value}`}
                className={`mt-0.5 size-4 ${focusRing}`}
              />
              <span>
                <span className="font-medium">{a.label}</span>
                <span
                  id={`token-access-${a.value}`}
                  className="block text-xs text-neutral-600 dark:text-neutral-400"
                >
                  {a.hint}
                </span>
              </span>
            </label>
          ))}
        </fieldset>
        <div>
          <Button type="submit" disabled={create.isPending}>
            {create.isPending ? "Creating…" : "Create token"}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function NewTokenPanel({ reveal, onDismiss }: { reveal: Reveal; onDismiss: () => void }) {
  const [copied, setCopied] = useState<"idle" | "copied" | "failed">("idle");

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(reveal.plaintext);
      setCopied("copied");
    } catch {
      setCopied("failed");
    }
  };

  return (
    <section
      aria-labelledby="new-token-heading"
      className="rounded-lg border border-green-300 bg-green-50 p-4 dark:border-green-900 dark:bg-green-950"
    >
      <h2 id="new-token-heading" className={`${sectionHeading} text-green-900 dark:text-green-100`}>
        Token “{reveal.name}” created
      </h2>
      <p className="mt-1 text-sm text-green-900 dark:text-green-100">
        Copy it now. It is shown once and cannot be retrieved later. Send it on each request as the
        header <code className="font-mono">Authorization: Bearer &lt;token&gt;</code>.
      </p>
      <output
        aria-label="Token"
        data-testid="token-plaintext"
        className="mt-3 block break-all rounded-md border border-green-300 bg-white px-3 py-2 font-mono text-sm text-neutral-900 select-all dark:border-green-800 dark:bg-neutral-900 dark:text-neutral-100"
      >
        {reveal.plaintext}
      </output>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button variant="secondary" onClick={copy}>
          Copy
        </Button>
        <Button variant="secondary" onClick={onDismiss}>
          Dismiss
        </Button>
        <span role="status" className="text-sm text-green-900 dark:text-green-100">
          {copied === "copied"
            ? "Copied."
            : copied === "failed"
              ? "Copy failed; select the text instead."
              : ""}
        </span>
      </div>
    </section>
  );
}

/** Lets a phone carry the recipes, or stops it. The phone finds out when it next connects. */
function PhoneRecipes({ token }: { token: ApiToken }) {
  const change = usePhoneRecipes();
  const allowed = token.scopes.includes(RECIPES_SCOPE);
  const words = allowed ? "Stop recipes" : "Allow recipes";

  return (
    <div className="flex flex-wrap items-center gap-3 lg:justify-end">
      <span role="status" className="text-sm empty:hidden">
        {change.isSuccess
          ? allowed
            ? "The recipes reach this phone when it next connects."
            : "The recipes leave this phone when it next connects."
          : ""}
      </span>
      {change.isError ? (
        <span role="alert" className="text-sm text-red-700 dark:text-red-300">
          {errorMessage(change.error)}
        </span>
      ) : null}
      <Button
        variant="secondary"
        disabled={change.isPending}
        onClick={() => change.mutate({ id: token.id, allowed: !allowed })}
        aria-label={`${words} for ${token.name}`}
      >
        {words}
      </Button>
    </div>
  );
}

function TokenRow({ token, onRevoked }: { token: ApiToken; onRevoked: () => void }) {
  const revoke = useRevokeToken();
  const [confirming, setConfirming] = useState(false);
  const revoked = token.revoked_at !== null;

  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3">
      <div className="min-w-0 lg:flex-1">
        <p
          className={`font-medium ${revoked ? "text-neutral-600 dark:text-neutral-400 line-through" : ""}`}
        >
          {token.name}
        </p>
        <p className="text-xs text-neutral-600 dark:text-neutral-400">
          {accessLabel(token.scopes)}
          {" · "}
          Created <time dateTime={token.created_at}>{formatDateTime(token.created_at)}</time>
          {" · "}
          {token.last_used_at ? (
            <>
              {isPhone(token) ? "Last connected" : "Last used"}{" "}
              <time dateTime={token.last_used_at}>{formatDateTime(token.last_used_at)}</time>
            </>
          ) : isPhone(token) ? (
            "Never connected"
          ) : (
            "Never used"
          )}
          {revoked ? (
            <>
              {" · "}Revoked{" "}
              <time dateTime={token.revoked_at ?? ""}>{formatDateTime(token.revoked_at)}</time>
            </>
          ) : null}
        </p>
        {isQuiet(token) ? (
          <p className="mt-1 text-sm">
            This phone hasn’t connected for over a week. If it has receipts to send, open the
            Receipts app on it at home.
          </p>
        ) : null}
        {revoke.isError ? (
          <p role="alert" className="mt-1 text-xs text-red-700 dark:text-red-300">
            {errorMessage(revoke.error)}
          </p>
        ) : null}
      </div>
      {isPhone(token) && !revoked && !confirming ? <PhoneRecipes token={token} /> : null}
      {revoked ? null : confirming ? (
        <div className="flex gap-2" role="group" aria-label={`Confirm revoking ${token.name}`}>
          <Button
            variant="danger"
            disabled={revoke.isPending}
            onClick={() =>
              revoke.mutate(token.id, {
                onSuccess: onRevoked,
                onSettled: () => setConfirming(false),
              })
            }
          >
            {revoke.isPending ? "Revoking…" : "Confirm revoke"}
          </Button>
          <Button variant="secondary" className={focusRing} onClick={() => setConfirming(false)}>
            Cancel
          </Button>
        </div>
      ) : (
        <Button
          variant="danger"
          onClick={() => setConfirming(true)}
          aria-label={`Revoke ${token.name}`}
        >
          Revoke
        </Button>
      )}
    </li>
  );
}
