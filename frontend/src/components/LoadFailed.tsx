import { errorMessage } from "../api/client";
import { Alert, Button } from "./ui";

/** Part of a page that didn't load: says so, with a way to try again. */
export function LoadFailed({
  query,
  what,
}: {
  query: { error: unknown; isFetching: boolean; refetch: () => unknown };
  what: string;
}) {
  return (
    <Alert tone="error">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span>
          Couldn&rsquo;t load {what}. {errorMessage(query.error)}
        </span>
        <Button
          variant="secondary"
          disabled={query.isFetching}
          onClick={() => void query.refetch()}
        >
          {query.isFetching ? "Trying…" : "Try again"}
        </Button>
      </div>
    </Alert>
  );
}
