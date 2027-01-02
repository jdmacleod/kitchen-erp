import { useEffect, useRef, useState, type RefObject, type SyntheticEvent } from "react";
import { useConnectPhone, type ConnectedPhone } from "../../api/capture";
import { errorMessage } from "../../api/client";
import { useHealth, useTokens } from "../../api/queries";
import type { FocusOnClose } from "../Dialog";
import { Drawer } from "../Drawer";
import { Alert, Button, Field, sectionHeading } from "../ui";

/** Whether an address names the machine it is typed on. The server refuses these too. */
function onlyThisComputer(address: string): boolean {
  try {
    const host = new URL(address).hostname;
    return (
      host === "localhost" ||
      host.endsWith(".localhost") ||
      host === "0.0.0.0" ||
      host === "[::1]" ||
      host.startsWith("127.")
    );
  } catch {
    return false;
  }
}

/** "Connect a phone" (19, 6A): makes a phone's token. The page then shows its code. */
export function ConnectPhoneDrawer({
  onClose,
  onConnected,
  returnFocus,
}: {
  onClose: () => void;
  onConnected: (phone: ConnectedPhone) => void;
  /** Set to "caller" by the page, because the code takes the focus. */
  returnFocus: RefObject<FocusOnClose>;
}) {
  const connect = useConnectPhone();
  const [name, setName] = useState("");
  // The address this page came from is known to work, unless it is this computer's own.
  const known = useHealth().data?.server_address ?? "";
  const origin = window.location.origin;
  const suggested = onlyThisComputer(origin) ? known : origin;
  const [typed, setTyped] = useState<string | null>(null);
  const address = typed ?? suggested;
  const unreachable = onlyThisComputer(address.trim());

  const onSubmit = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (unreachable) return;
    connect.mutate({ name: name.trim(), address: address.trim() }, { onSuccess: onConnected });
  };

  return (
    <Drawer
      title="Connect a phone"
      thing="phone"
      dirty={name.trim() !== "" || address !== suggested}
      onClose={onClose}
      returnFocus={returnFocus}
      formId="connect-phone"
      primaryLabel="Show the code"
      busy={connect.isPending}
      busyLabel="Making the code…"
    >
      <form id="connect-phone" onSubmit={onSubmit} className="flex flex-col gap-4">
        <p className="text-sm text-neutral-600 dark:text-neutral-400">
          For the phone app, which is still being built. The phone can send receipts, read your list
          of stores and carry your recipes, and nothing else.
        </p>
        {connect.isError ? <Alert tone="error">{errorMessage(connect.error)}</Alert> : null}
        <Field
          id="phone-name"
          label="Phone"
          type="text"
          autoComplete="off"
          required
          maxLength={200}
          value={name}
          onChange={(e) => setName(e.target.value)}
          hint="Whose phone it is, so you know which one to revoke."
        />
        <Field
          id="phone-address"
          label="Server address"
          type="url"
          autoComplete="off"
          required
          maxLength={300}
          value={address}
          onChange={(e) => setTyped(e.target.value)}
          hint={
            suggested
              ? "How the phone reaches this server at home."
              : "This server's address on your home network, such as http://192.168.1.20:8080."
          }
        />
        {unreachable ? (
          <Alert tone="error">
            {"A phone can't reach this address: it means the phone itself. "}
            {known ? `Use ${known}.` : "Use this server's address on your home network."}
          </Alert>
        ) : null}
      </form>
    </Drawer>
  );
}

/** The new phone's code, on the page until dismissed, as a new token is. */
export function PhoneCode({ phone, onDone }: { phone: ConnectedPhone; onDone: () => void }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);

  return (
    <section
      aria-labelledby="phone-code-heading"
      className="rounded-lg border border-green-300 bg-green-50 p-4 dark:border-green-900 dark:bg-green-950"
    >
      <h2
        id="phone-code-heading"
        ref={heading}
        tabIndex={-1}
        className={`${sectionHeading} text-green-900 outline-none dark:text-green-100`}
      >
        Scan this with “{phone.token.name}”
      </h2>
      <p className="mt-1 text-sm text-green-900 dark:text-green-100">
        In Receipts on the phone, open its settings, choose “Scan the server’s code” and point it
        here. The code is shown once and holds the phone’s key, so don’t share a picture of it.
      </p>
      <QrCode rows={phone.code} label={`Connection code for ${phone.token.name}`} />
      <PhoneProgress phone={phone} />
      <Button variant="secondary" onClick={onDone}>
        Done
      </Button>
    </section>
  );
}

/** Waits for the phone's first request, and says what to check until it comes. */
function PhoneProgress({ phone }: { phone: ConnectedPhone }) {
  const [connected, setConnected] = useState(false);
  const tokens = useTokens(connected ? false : 3_000);
  const used = tokens.data?.some((t) => t.id === phone.token.id && t.last_used_at) ?? false;
  if (used && !connected) setConnected(true);

  return (
    <div className="mb-4 text-sm text-green-900 dark:text-green-100">
      <p role="status" className="font-medium">
        {connected ? `“${phone.token.name}” is connected.` : "Waiting for the phone…"}
      </p>
      {connected ? null : (
        <>
          <p className="mt-2">If it can’t connect:</p>
          <ul className="mt-1 list-disc space-y-1 pl-5">
            <li>
              Open <span className="break-all font-medium">{phone.address}</span> in Safari on the
              phone. If this site doesn’t appear, check that the phone is on your home Wi-Fi and
              that the address is right.
            </li>
            <li>
              If the site does appear, turn on Local Network for Receipts in the phone’s Settings
              app.
            </li>
          </ul>
        </>
      )}
    </div>
  );
}

/** The clear border a reader needs around the code, in squares. */
const MARGIN = 4;

/** Dark on light in both themes, because many readers can't read one reversed. */
function QrCode({ rows, label }: { rows: string[]; label: string }) {
  const size = rows.length + 2 * MARGIN;
  const squares = rows.flatMap((row, y) =>
    Array.from(row).flatMap((square, x) =>
      square === "1" ? [`M${x + MARGIN} ${y + MARGIN}h1v1h-1z`] : [],
    ),
  );
  return (
    <svg
      role="img"
      aria-label={label}
      viewBox={`0 0 ${size} ${size}`}
      shapeRendering="crispEdges"
      className="my-4 block w-full max-w-72 rounded-md bg-white text-neutral-950"
    >
      <path d={squares.join("")} fill="currentColor" />
    </svg>
  );
}
