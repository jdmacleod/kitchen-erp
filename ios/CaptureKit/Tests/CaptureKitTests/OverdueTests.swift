import Foundation
import Testing

@testable import CaptureKit

@Suite struct OverdueTests {
  private let now = Date(timeIntervalSince1970: 1_798_000_000)
  private func ago(days: Double) -> Date { now.addingTimeInterval(-days * 24 * 3600) }

  private func shelf(
    scanned days: Double..., settle: (inout Receipt) -> Void = { _ in }
  ) -> Shelf {
    Shelf(
      receipts: days.map {
        var receipt = Receipt(
          id: UUID(), scannedAt: ago(days: $0), day: "2026-12-20", name: "2026-12-20-unknown-store",
          store: nil, pageCount: 1, sha256: "", byteCount: 0)
        settle(&receipt)
        return receipt
      })
  }

  @Test func aDayAwayIsNotOverdue() {
    #expect(shelf(scanned: 1).overdue(lastReached: ago(days: 1), at: now) == nil)
    #expect(shelf(scanned: 2.9).overdue(lastReached: ago(days: 2.9), at: now) == nil)
  }

  @Test func afterThreeDaysItSaysSinceWhen() {
    #expect(shelf(scanned: 3).overdue(lastReached: ago(days: 4), at: now) == ago(days: 4))
    #expect(shelf(scanned: 0.1, 5).overdue(lastReached: ago(days: 3), at: now) == ago(days: 3))
    // Never reached: since the oldest receipt.
    #expect(shelf(scanned: 1, 6).overdue(lastReached: nil, at: now) == ago(days: 6))
  }

  @Test func aNewReceiptAfterLongAwayIsNotOverdue() {
    #expect(shelf(scanned: 0.1).overdue(lastReached: ago(days: 14), at: now) == nil)
  }

  @Test func withNothingWaitingItNeverIs() {
    #expect(shelf().overdue(lastReached: ago(days: 90), at: now) == nil)
    let sent = shelf(scanned: 30) { $0.document = UUID() }
    #expect(sent.overdue(lastReached: ago(days: 30), at: now) == nil)
    let refused = shelf(scanned: 30) { $0.refusal = .tooLarge }
    #expect(refused.overdue(lastReached: ago(days: 30), at: now) == nil)
  }
}

/// The server answered, and then the connection dropped before the store list came. That is
/// contact all the same, so the report says so.
@Test func aConnectionLostAfterTheGreetingIsStillContact() async throws {
  let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
  defer { try? FileManager.default.removeItem(at: root) }
  let server = FakeServer()
  let report = try await Sync(
    Connection(code: code("http://kitchen.local:8080")), receipts: ReceiptStore(root: root),
    storeList: StoreList(root: root)
  ) { request, body in
    if request.url?.lastPathComponent == "stores" { throw URLError(.networkConnectionLost) }
    return try await server.answer(request, body)
  }.run(claim: { _ in true }, progress: {})
  #expect(report.trouble == .unreachable && report.connection != nil)
  #expect(StoreList(root: root).updatedAt == nil)
}
