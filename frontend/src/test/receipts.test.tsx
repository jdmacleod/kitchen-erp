import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { IngestJob } from "../api/ingest";
import { units } from "./catalog-fixtures";
import { adminUser, jsonResponse, mockApi, renderApp } from "./helpers";
import {
  batchOf,
  batchRoutes,
  ingestJobId,
  receiptDocumentId,
  receiptPurchaseId,
} from "./purchase-fixtures";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

// attempts mirrors the backend: zeroed whenever a stage succeeds or a job is
// retried, incremented only by a failed attempt.
const reviewJob: IngestJob = {
  id: ingestJobId,
  receipt_document_id: receiptDocumentId,
  stage: "review",
  status: "needs_review",
  attempts: 0,
  last_error: null,
  purchase_id: receiptPurchaseId,
  created_at: "2026-09-20T18:05:30Z",
  updated_at: "2026-09-20T18:06:00Z",
};
const failedJob: IngestJob = {
  ...reviewJob,
  id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9102",
  stage: "ocr",
  status: "failed",
  attempts: 5,
  last_error: "ocr_unavailable",
  purchase_id: null,
};

function baseRoutes(jobs: () => IngestJob[]) {
  return {
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /ingest-jobs": () => jsonResponse(200, { items: jobs() }),
    ...batchRoutes(jobs),
  };
}

describe("receipts", () => {
  it("uploads the photo as multipart with an idempotency key and lists the new job", async () => {
    let jobs: IngestJob[] = [];
    const calls = mockApi({
      ...baseRoutes(() => jobs),
      "POST /receipts": () => {
        jobs = [{ ...reviewJob, stage: "ocr", status: "pending", purchase_id: null }];
        return jsonResponse(201, { document: { id: receiptDocumentId }, job: jobs[0] });
      },
    });
    const user = userEvent.setup();
    renderApp("/shop/receipts");
    expect(await screen.findByText("No receipts yet")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Upload" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose a receipt photo or PDF.");

    // A synthetic image; no real receipt is ever part of the tree.
    const file = new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], "slip.png", {
      type: "image/png",
    });
    await user.upload(screen.getByLabelText("Receipt photos or PDFs"), file);
    await user.click(screen.getByRole("button", { name: "Upload" }));

    const post = await waitFor(() => {
      const found = calls.find((c) => c.method === "POST" && c.path === "/receipts");
      expect(found).toBeDefined();
      return found;
    });
    expect(post?.headers.get("Idempotency-Key")).toMatch(UUID);
    // The JSON client is bypassed: no content type is forced, so the browser sets the multipart boundary.
    expect(post?.headers.get("Content-Type")).toBeNull();
    expect(post?.body).toBeUndefined();
    expect(await screen.findByTestId("notice")).toHaveTextContent(
      "Receipt uploaded. It'll appear in Needs you once it's read.",
    );
    const list = await screen.findByRole("list", { name: "Receipts in this upload" });
    expect(within(list).getByTestId("ingest-job")).toHaveAttribute("data-status", "pending");
    expect(within(list).getByText("waiting to be read")).toBeInTheDocument();
  });

  // Regression: a batch of receipts all uploaded before said "Uploaded 0 receipts.
  // They'll appear…", and one removed before counted as uploaded. Found by
  // /devex-review on 2026-10-05.
  it("says which receipts are read again and which aren't", async () => {
    let n = 0;
    mockApi({
      ...baseRoutes(() => []),
      "POST /receipts": () => {
        n += 1;
        const job = {
          ...reviewJob,
          id: `0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9b0${n}`,
          stage: "captured",
          status: "pending",
          purchase_id: null,
        };
        return jsonResponse(200, {
          document: { id: receiptDocumentId },
          job,
          created: false,
          revived: n === 1,
        });
      },
    });
    const user = userEvent.setup();
    renderApp("/shop/receipts");
    await screen.findByText("No receipts yet");
    const files = ["a.png", "b.png", "c.png"].map(
      (name) => new File([new Uint8Array([1, 2, 3])], name, { type: "image/png" }),
    );
    await user.upload(screen.getByLabelText("Receipt photos or PDFs"), files);
    await user.click(screen.getByRole("button", { name: "Upload" }));
    expect(await screen.findByTestId("notice")).toHaveTextContent(
      "1 removed before is being read again. It'll appear in Needs you once read. 2 were uploaded before and aren't read again.",
    );
  });

  it("uploads several receipts in turn and says what happened to all of them", async () => {
    // One already uploaded, two new: one notice, not three.
    let n = 0;
    const calls = mockApi({
      ...baseRoutes(() => []),
      "POST /receipts": () => {
        n += 1;
        const job = {
          ...reviewJob,
          id: `0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9a0${n}`,
          stage: "captured",
          status: "pending",
          purchase_id: null,
        };
        return n === 2
          ? jsonResponse(200, { document: { id: receiptDocumentId }, job, created: false })
          : jsonResponse(201, { document: { id: receiptDocumentId }, job, created: true });
      },
    });
    const user = userEvent.setup();
    renderApp("/shop/receipts");
    await screen.findByText("No receipts yet");
    const files = ["a.png", "b.png", "c.pdf"].map(
      (name) =>
        new File([new Uint8Array([1, 2, 3])], name, {
          type: name.endsWith(".pdf") ? "application/pdf" : "image/png",
        }),
    );
    await user.upload(screen.getByLabelText("Receipt photos or PDFs"), files);
    await user.click(screen.getByRole("button", { name: "Upload" }));
    expect(await screen.findByTestId("notice")).toHaveTextContent(
      "Uploaded 2 receipts. They'll appear in Needs you once read. 1 was uploaded before and isn't read again.",
    );
    expect(calls.filter((c) => c.method === "POST" && c.path === "/receipts")).toHaveLength(3);
    // One batch for all three, opened before any is sent (issue 122).
    const opened = calls.filter((c) => c.method === "POST" && c.path === "/upload-batches");
    expect(opened).toHaveLength(1);
    expect(opened[0].body).toEqual({ file_count: 3 });
    expect(
      calls.findIndex((c) => c.path === "/upload-batches" && c.method === "POST"),
    ).toBeLessThan(calls.findIndex((c) => c.path === "/receipts" && c.method === "POST"));
  });

  it("offers to view, not review, the purchase of a finished job", async () => {
    mockApi(baseRoutes(() => [{ ...reviewJob, status: "done", stage: "committed" }]));
    renderApp("/shop/receipts");
    const list = await screen.findByRole("list", { name: "Receipts in this upload" });
    const [row] = within(list).getAllByTestId("ingest-job");
    expect(row).toHaveTextContent("done");
    expect(within(row).getByRole("link", { name: "View purchase" })).toHaveAttribute(
      "href",
      `/shop/purchases/${receiptPurchaseId}`,
    );
  });

  it("links a job that is ready to review to its purchase and offers retry on a failed one", async () => {
    let jobs = [reviewJob, failedJob];
    const calls = mockApi({
      ...baseRoutes(() => jobs),
      [`POST /ingest-jobs/${failedJob.id}/retry`]: () => {
        jobs = [reviewJob, { ...failedJob, status: "pending", attempts: 0, last_error: null }];
        return jsonResponse(200, jobs[1]);
      },
    });
    const user = userEvent.setup();
    renderApp("/shop/receipts");

    const list = await screen.findByRole("list", { name: "Receipts in this upload" });
    const rows = within(list).getAllByTestId("ingest-job");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("ready to review");
    expect(within(rows[0]).getByRole("link", { name: "Review purchase" })).toHaveAttribute(
      "href",
      `/shop/purchases/${receiptPurchaseId}`,
    );
    expect(within(rows[0]).queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
    expect(rows[1]).toHaveTextContent("failed");
    expect(rows[1]).toHaveTextContent("ocr_unavailable");
    expect(within(rows[1]).getByRole("button", { name: "Enter by hand" })).toBeInTheDocument();

    await user.click(within(rows[1]).getByRole("button", { name: "Retry" }));
    await waitFor(() =>
      expect(
        calls.some((c) => c.method === "POST" && c.path === `/ingest-jobs/${failedJob.id}/retry`),
      ).toBe(true),
    );
    await waitFor(() =>
      expect(
        within(screen.getByRole("list", { name: "Receipts in this upload" })).getAllByTestId(
          "ingest-job",
        )[1],
      ).toHaveAttribute("data-status", "pending"),
    );
  });

  it("pins the job an inbox item names, even when it is not among the newest listed", async () => {
    mockApi({
      ...baseRoutes(() => [reviewJob]),
      [`GET /ingest-jobs/${failedJob.id}`]: () => jsonResponse(200, failedJob),
    });
    renderApp(`/shop/receipts?job=${failedJob.id}`);

    const pinned = await screen.findByRole("heading", { name: "From your inbox" });
    const card = pinned.parentElement!;
    const row = await within(card).findByTestId("ingest-job");
    expect(row).toHaveAttribute("data-status", "failed");
    expect(within(row).getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "Enter by hand" })).toBeInTheDocument();
    const list = await screen.findByRole("list", { name: "Receipts in this upload" });
    expect(within(list).getAllByTestId("ingest-job")).toHaveLength(1);
  });

  it("lists the pinned job once, above the others", async () => {
    mockApi({
      ...baseRoutes(() => [reviewJob, failedJob]),
      [`GET /ingest-jobs/${failedJob.id}`]: () => jsonResponse(200, failedJob),
    });
    renderApp(`/shop/receipts?job=${failedJob.id}`);
    await screen.findByRole("heading", { name: "From your inbox" });
    const list = await screen.findByRole("list", { name: "Receipts in this upload" });
    const rows = within(list).getAllByTestId("ingest-job");
    expect(rows).toHaveLength(1);
    expect(rows[0]).toHaveAttribute("data-status", "needs_review");
  });

  it("keeps a listed job in the list when the pinned card cannot load it", async () => {
    mockApi({
      ...baseRoutes(() => [reviewJob, failedJob]),
      [`GET /ingest-jobs/${failedJob.id}`]: () =>
        jsonResponse(500, { error: { code: "internal", message: "Something went wrong." } }),
    });
    renderApp(`/shop/receipts?job=${failedJob.id}`);
    const pinned = await screen.findByRole("heading", { name: "From your inbox" });
    expect(await within(pinned.parentElement!).findByRole("alert")).toBeInTheDocument();
    const list = await screen.findByRole("list", { name: "Receipts in this upload" });
    const rows = within(list).getAllByTestId("ingest-job");
    expect(rows.map((r) => r.getAttribute("data-status"))).toEqual(["needs_review", "failed"]);
    expect(within(rows[1]).getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("follows a retried pinned job until it finishes", async () => {
    let job: IngestJob = failedJob;
    let reads = 0;
    mockApi({
      ...baseRoutes(() => [reviewJob]),
      [`GET /ingest-jobs/${failedJob.id}`]: () => {
        reads += 1;
        // Pending on the read after the retry, finished on the next poll.
        if (job.status === "pending" && reads > 2)
          job = { ...job, status: "needs_review", stage: "review", purchase_id: receiptPurchaseId };
        return jsonResponse(200, job);
      },
      [`POST /ingest-jobs/${failedJob.id}/retry`]: () => {
        job = { ...failedJob, status: "pending", attempts: 0, last_error: null };
        return jsonResponse(200, job);
      },
    });
    const user = userEvent.setup();
    renderApp(`/shop/receipts?job=${failedJob.id}`);
    const pinned = await screen.findByRole("heading", { name: "From your inbox" });
    const card = pinned.parentElement!;
    await user.click(await within(card).findByRole("button", { name: "Retry" }));
    await waitFor(
      () =>
        expect(within(card).getByTestId("ingest-job")).toHaveAttribute(
          "data-status",
          "needs_review",
        ),
      { timeout: 6000 },
    );
    expect(within(card).getByRole("link", { name: "Review purchase" })).toHaveAttribute(
      "href",
      `/shop/purchases/${receiptPurchaseId}`,
    );
  }, 10_000);

  it("says what a failure means and what to change, keeping the code for a bug report", async () => {
    // A model that was simply given too little time used to read `model_unavailable`,
    // which sends the owner to check a model server that is working (issue #14).
    const timedOut: IngestJob = {
      ...failedJob,
      stage: "lines",
      last_error: "model_timeout",
      last_error_detail: "ReadTimeout after 120s",
    };
    mockApi(baseRoutes(() => [timedOut]));
    renderApp("/shop/receipts");

    const row = within(
      await screen.findByRole("list", { name: "Receipts in this upload" }),
    ).getByTestId("ingest-job");
    expect(row).toHaveTextContent("The model server answered too slowly");
    expect(row).toHaveTextContent("LLM_TIMEOUT_SECONDS");
    expect(row).toHaveTextContent("(model_timeout: ReadTimeout after 120s)");
  });

  it("calls a pending job that has already failed an attempt retrying, not queued", async () => {
    // A job looping on a retry used to be indistinguishable from one that had
    // not started (issue #13).
    const retrying: IngestJob = {
      ...failedJob,
      status: "pending",
      attempts: 3,
      last_error: "model_unavailable",
      last_error_detail: "ConnectError",
    };
    mockApi(
      baseRoutes(() => [
        retrying,
        { ...failedJob, status: "pending", attempts: 0, last_error: null },
      ]),
    );
    renderApp("/shop/receipts");

    const rows = within(
      await screen.findByRole("list", { name: "Receipts in this upload" }),
    ).getAllByTestId("ingest-job");
    expect(rows[0]).toHaveTextContent("retrying");
    expect(rows[0]).toHaveTextContent("The model server could not be reached");
    expect(rows[1]).toHaveTextContent("waiting to be read");
  });

  it("falls back to the bare code for a code it has no sentence for", async () => {
    // Visible rather than hidden behind "something went wrong": an unprosed code
    // on screen is the prompt to add one.
    mockApi(baseRoutes(() => [{ ...failedJob, last_error: "a_code_from_the_future" }]));
    renderApp("/shop/receipts");

    const row = within(
      await screen.findByRole("list", { name: "Receipts in this upload" }),
    ).getByTestId("ingest-job");
    expect(row).toHaveTextContent("a_code_from_the_future");
  });

  it("tells two failed receipts apart by their own thumbnails (#28)", async () => {
    const otherDocument = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9002";
    const second: IngestJob = {
      ...failedJob,
      id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9103",
      receipt_document_id: otherDocument,
      created_at: "2026-09-20T18:06:30Z",
    };
    mockApi(baseRoutes(() => [second, failedJob]));
    renderApp("/shop/receipts");

    const rows = await screen.findAllByTestId("ingest-job");
    const thumbs = rows.map((row) => row.querySelector("img")?.getAttribute("src"));
    expect(thumbs).toEqual([
      `/api/v1/receipts/${otherDocument}/image?width=320`,
      `/api/v1/receipts/${receiptDocumentId}/image?width=320`,
    ]);
    const open = within(rows[0]).getByRole("link", { name: /^Open the receipt uploaded/ });
    expect(open).toHaveAttribute("href", `/api/v1/receipts/${otherDocument}/image`);
  });

  // 1.5: an upload still succeeds while the model server is down, and then sits
  // unread, which reads as the upload failing. The page says so instead.
  describe("model server outage", () => {
    const outage = (status: string, summary: string | null) => ({
      ...baseRoutes(() => []),
      "GET /health": () =>
        jsonResponse(200, {
          status: status === "ok" ? "ok" : "degraded",
          checks: { model_server: { status, summary } },
        }),
    });

    it("says receipts will wait when the model server is degraded", async () => {
      mockApi(outage("degraded", "host.docker.internal:11434"));
      renderApp("/shop/receipts");
      expect(await screen.findByText(/The model server isn't answering/)).toBeInTheDocument();
    });

    it("says it for a failed model server too", async () => {
      mockApi(outage("failed", "host.docker.internal:11434"));
      renderApp("/shop/receipts");
      expect(await screen.findByText(/The model server isn't answering/)).toBeInTheDocument();
    });

    it("says nothing when the model server is answering", async () => {
      mockApi(outage("ok", "host.docker.internal:11434"));
      renderApp("/shop/receipts");
      await screen.findByRole("heading", { level: 1, name: "Receipts" });
      expect(screen.queryByText(/The model server isn't answering/)).not.toBeInTheDocument();
    });

    it("says nothing when no model server is configured", async () => {
      // No summary is how an unconfigured server reads: there is no outage to
      // report if there is no server.
      mockApi(outage("degraded", null));
      renderApp("/shop/receipts");
      await screen.findByRole("heading", { level: 1, name: "Receipts" });
      expect(screen.queryByText(/The model server isn't answering/)).not.toBeInTheDocument();
    });

    it("says nothing before /health has answered", async () => {
      // A pending check knows nothing; flashing a warning on every page load
      // would train people to ignore it.
      mockApi({
        ...baseRoutes(() => []),
        "GET /health": () => new Promise<Response>(() => undefined),
      });
      renderApp("/shop/receipts");
      await screen.findByRole("heading", { level: 1, name: "Receipts" });
      expect(screen.queryByText(/The model server isn't answering/)).not.toBeInTheDocument();
    });
  });

  it("shows a readable top of the page until the store is known (#457)", async () => {
    // Four receipts sent together are waiting under one time; at list size every
    // page of small print looks the same, and so did every link's name.
    const waiting: IngestJob = {
      ...reviewJob,
      stage: "captured",
      status: "pending",
      purchase_id: null,
    };
    const readDocument = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9003";
    const read: IngestJob = {
      ...reviewJob,
      id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9104",
      receipt_document_id: readDocument,
    };
    const batch = batchOf([waiting, read]);
    batch.receipts[1].store = "Gullwing Grocer";
    mockApi({
      ...baseRoutes(() => [waiting, read]),
      "GET /upload-batches": () => jsonResponse(200, { items: [batch] }),
    });
    renderApp("/shop/receipts");

    const first = await screen.findByRole("link", {
      name: /^Open the receipt uploaded .*, receipt 1 of 2$/,
    });
    const second = screen.getByRole("link", {
      name: /^Open the receipt uploaded .*, receipt 2 of 2$/,
    });
    expect(first.querySelector("img")).toHaveAttribute(
      "src",
      `/api/v1/receipts/${receiptDocumentId}/image?width=320`,
    );
    expect(second.querySelector("img")).toHaveAttribute(
      "src",
      `/api/v1/receipts/${readDocument}/image?width=96`,
    );
    // The size on the page is the fix, not only the size asked for: both crop from the top.
    expect(first.querySelector("img")).toHaveClass("h-24", "w-40", "object-cover", "object-top");
    expect(second.querySelector("img")).toHaveClass("h-16", "w-12", "object-cover", "object-top");
  });
});
