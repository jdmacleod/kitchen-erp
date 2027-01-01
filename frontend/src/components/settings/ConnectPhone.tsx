import { useEffect, useRef, useState, type SyntheticEvent } from "react";
import { useConnectPhone, type ConnectedPhone } from "../../api/capture";
import { errorMessage } from "../../api/client";
import { Alert, Button, Card, Field, sectionHeading } from "../ui";

/** Whether an address names the machine it is typed on, which a phone can't reach. */
function onlyThisComputer(address: string): boolean {
  try {
    const host = new URL(address).hostname;
    return host === "localhost" || host === "[::1]" || host.startsWith("127.");
  } catch {
    return false;
  }
}

/** "Connect a phone" (19, 6A): makes a phone's token and shows it once, as a code. */
export function ConnectPhone({
  phone,
  onConnected,
  onDone,
}: {
  phone: ConnectedPhone | null;
  onConnected: (phone: ConnectedPhone) => void;
  onDone: () => void;
}) {
  const connect = useConnectPhone();
  const [name, setName] = useState("");
  const [address, setAddress] = useState(window.location.origin);

  if (phone) {
    return <PhoneCode phone={phone} onDone={onDone} />;
  }

  const onSubmit = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    connect.mutate(
      { name: name.trim(), address: address.trim() },
      {
        onSuccess: (made) => {
          setName("");
          // The code holds the token: once shown, it stays only on the screen.
          connect.reset();
          onConnected(made);
        },
      },
    );
  };

  return (
    <Card>
      <form
        onSubmit={onSubmit}
        className="flex flex-col gap-4"
        aria-labelledby="connect-phone-heading"
      >
        <div>
          <h2 id="connect-phone-heading" className={sectionHeading}>
            Connect a phone
          </h2>
          <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
            For the receipt capture app, which is still being built. The phone can send receipts and
            read your list of stores, and nothing else.
          </p>
        </div>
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
          onChange={(e) => setAddress(e.target.value)}
          hint={
            onlyThisComputer(address)
              ? "A phone can't reach this address. Use this server's address on your home network."
              : "How the phone reaches this server at home."
          }
        />
        <div>
          <Button type="submit" disabled={connect.isPending}>
            {connect.isPending ? "Making the code…" : "Show the code"}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function PhoneCode({ phone, onDone }: { phone: ConnectedPhone; onDone: () => void }) {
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
        Open the capture app and point it at the code. It is shown once and holds the phone’s key,
        so don’t share a picture of it. The phone will look for this server at{" "}
        <span className="break-all font-medium">{phone.address}</span>.
      </p>
      <QrCode rows={phone.code} label={`Connection code for ${phone.token.name}`} />
      <Button variant="secondary" onClick={onDone}>
        Done
      </Button>
    </section>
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
