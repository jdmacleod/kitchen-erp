import Foundation
import Testing

@testable import CaptureKit

@Suite struct ReceiptNameTests {
  @Test(arguments: [
    ("Larkspur Market", "larkspur-market"),
    ("  Gullwing   Grocer & Sons ", "gullwing-grocer-sons"),
    ("Plum's Café", "plums-cafe"),
    ("Plum’s No. 7", "plums-no-7"),
    ("北風市場", "北風市場"),
    ("!!!", "unknown-store"),
    ("", "unknown-store"),
  ])
  func storeNamesBecomeLabels(name: String, slug: String) {
    #expect(ReceiptName.slug(name) == slug)
  }

  @Test func aRepeatedNameIsNumbered() {
    let day = "2026-12-27"
    let first = ReceiptName.make(day: day, storeName: "Larkspur Market", taken: [])
    #expect(first == "2026-12-27-larkspur-market")
    let second = ReceiptName.make(day: day, storeName: "Larkspur Market", taken: [first])
    #expect(second == "2026-12-27-larkspur-market-2")
    let third = ReceiptName.make(day: day, storeName: "Larkspur Market", taken: [first, second])
    #expect(third == "2026-12-27-larkspur-market-3")
  }

  @Test func noStoreIsSaidPlainly() {
    #expect(
      ReceiptName.make(day: "2026-12-27", storeName: nil, taken: []) == "2026-12-27-unknown-store")
  }

  /// 11 pm in Los Angeles is already the next day in UTC.
  @Test func theDateIsTheLocalOne() throws {
    let moment = try Date("2026-12-28T07:00:00Z", strategy: .iso8601)
    let west = try #require(TimeZone(identifier: "America/Los_Angeles"))
    #expect(ReceiptName.day(of: moment, in: west) == "2026-12-27")
    #expect(ReceiptName.day(of: moment, in: .gmt) == "2026-12-28")
  }

  @Test func aLabelsDateReadsBack() throws {
    let west = try #require(TimeZone(identifier: "America/Los_Angeles"))
    let date = try #require(ReceiptName.date(ofDay: "2026-11-02", in: west))
    #expect(ReceiptName.day(of: date, in: west) == "2026-11-02")
    #expect(ReceiptName.date(ofDay: "last week", in: west) == nil)
  }
}
