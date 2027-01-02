#if DEBUG
  import CaptureKit
  import Foundation

  /// Invented receipts for looking at the screens: run the app with `--sample-receipts`.
  /// They go in a fresh temporary folder, never among real ones.
  enum SampleReceipts {
    static let argument = "--sample-receipts"

    static func store() async throws -> ReceiptStore {
      let root = URL.temporaryDirectory.appending(path: "samples-\(UUID().uuidString)")
      let store = try ReceiptStore(root: root)
      let samples: [(String?, pages: Int)] = [
        ("Larkspur Market", 1), ("Gullwing Grocer", 3), (nil, 1), ("Larkspur Market", 1),
      ]
      for (hours, sample) in samples.enumerated() {
        _ = try await store.save(
          image: Data("sample \(hours)".utf8),
          pages: Array(repeating: Data("page".utf8), count: sample.pages),
          scannedAt: .now.addingTimeInterval(-3600 * Double(hours)), timeZone: .current,
          store: sample.0.map { StoreChoice(id: nil, name: $0, source: .person) })
      }
      return store
    }
  }
#endif
