#if DEBUG
  import CaptureKit
  import UIKit

  /// Invented receipts for looking at the screens: run the app with `--sample-receipts`.
  /// They go in a fresh temporary folder, never among real ones. "Scan a receipt" then adds
  /// one more, since a simulator has no camera.
  @MainActor
  enum SampleReceipts {
    static let areShown = CommandLine.arguments.contains("--sample-receipts")

    /// A phone with nothing on it: add `--first-run`.
    private static let isFirstRun = CommandLine.arguments.contains("--first-run")

    /// Scanned days ago by a phone that hasn't reached its server since: add `--overdue`,
    /// with a code whose address nothing answers at.
    private static let isOverdue = CommandLine.arguments.contains("--overdue")

    /// What "Scan the server's code" reads, from the environment, since a simulator can't.
    static let connectionCode = ProcessInfo.processInfo.environment["CONNECTION_CODE"]

    static func contents() async throws -> ShelfModel.Contents {
      let root = URL.temporaryDirectory.appending(path: "samples-\(UUID().uuidString)")
      let store = try ReceiptStore(root: root)
      let stores = StoreList(root: root)
      let kitchen = KitchenCopy(root: root)
      if isFirstRun {
        return .init(
          receipts: store, stores: stores, kitchen: kitchen, usesVault: false, isFirstRun: true)
      }
      let samples: [(String?, pages: Int)] = [
        ("Larkspur Market", 1), ("Gullwing Grocer", 3), (nil, 1), ("Larkspur Market", 1),
      ]
      let age: TimeInterval = isOverdue ? 5 * 24 * 3600 : 0
      for (hours, sample) in samples.enumerated() {
        _ = try await store.save(
          pages: pages(sample.pages),
          scannedAt: .now.addingTimeInterval(-3600 * Double(hours) - age),
          timeZone: .current,
          store: sample.0.map { StoreChoice(id: nil, name: $0, source: .person) })
      }
      try stores.replace(with: storeList)
      try SampleRecipes.keep(in: kitchen, at: .now.addingTimeInterval(-age - 2 * 3600))
      guard isOverdue, let connectionCode else {
        return .init(receipts: store, stores: stores, kitchen: kitchen, usesVault: false)
      }
      try FileManager.default.setAttributes(
        [.modificationDate: Date.now.addingTimeInterval(-age)],
        ofItemAtPath: root.appending(path: "stores.json").path)
      return .init(
        receipts: store, stores: stores, kitchen: kitchen, usesVault: false,
        connection: try Connection(code: connectionCode))
    }

    /// Invented stores in the open Atlantic. Set a simulator's location to 0.0005, -30 to be
    /// beside Plum Hollow Farm, or to 0.02, -30 to be between two stalls.
    private static var storeList: Data {
      let stores = [
        ("Plum Hollow Farm", "Shop", "0.0004"), ("Larkspur Market", "Hill Road", "0.0100"),
        ("Gullwing Grocer", "Harbour", "0.0150"), ("Nettle Bakery", "Stall 4", "0.0200"),
        ("Foxglove Cheese", "Stall 5", "0.0201"), ("Larkspur Market", "Old Mill", "0.0500"),
      ]
      let items = stores.map { vendor, place, latitude in
        """
        {"id":"\(UUID().uuidString)","vendor_name":"\(vendor)","location_name":"\(place)",
         "lat":"\(latitude)","lon":"-30","parent_location_id":null}
        """
      }
      return Data("{\"items\":[\(items.joined(separator: ","))]}".utf8)
    }

    /// Each scan is numbered: the server knows a receipt by its bytes, so two alike are one.
    private static var scans = 0

    static func pages(_ count: Int) -> [Data] {
      scans += 1
      let scan = scans
      return (1...count).map { number in
        let size = CGSize(width: 400, height: 560)
        return UIGraphicsImageRenderer(size: size).jpegData(withCompressionQuality: 0.9) {
          UIColor.white.setFill()
          $0.fill(CGRect(origin: .zero, size: size))
          let lines = ["INVENTED RECEIPT \(scan)", "PAGE \(number) OF \(count)", ""]
          let items = (1...9).map { "SAMPLE ITEM \($0)" }
          ((lines + items).joined(separator: "\n\n") as NSString).draw(
            in: CGRect(x: 32, y: 32, width: 336, height: 520),
            withAttributes: [.font: UIFont.monospacedSystemFont(ofSize: 17, weight: .regular)])
        }
      }
    }
  }
#endif
