#if DEBUG
  import CaptureKit
  import UIKit

  /// Invented receipts for looking at the screens: run the app with `--sample-receipts`.
  /// They go in a fresh temporary folder, never among real ones. "Scan a receipt" then adds
  /// one more, since a simulator has no camera.
  @MainActor
  enum SampleReceipts {
    static let areShown = CommandLine.arguments.contains("--sample-receipts")

    static func contents() async throws -> ShelfModel.Contents {
      let root = URL.temporaryDirectory.appending(path: "samples-\(UUID().uuidString)")
      let store = try ReceiptStore(root: root)
      let samples: [(String?, pages: Int)] = [
        ("Larkspur Market", 1), ("Gullwing Grocer", 3), (nil, 1), ("Larkspur Market", 1),
      ]
      for (hours, sample) in samples.enumerated() {
        _ = try await store.save(
          pages: pages(sample.pages), scannedAt: .now.addingTimeInterval(-3600 * Double(hours)),
          timeZone: .current,
          store: sample.0.map { StoreChoice(id: nil, name: $0, source: .person) })
      }
      return .init(receipts: store, stores: try StoreList(root: root).replace(with: storeList))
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

    static func pages(_ count: Int) -> [Data] {
      (1...count).map { number in
        let size = CGSize(width: 400, height: 560)
        return UIGraphicsImageRenderer(size: size).jpegData(withCompressionQuality: 0.9) {
          UIColor.white.setFill()
          $0.fill(CGRect(origin: .zero, size: size))
          let lines = ["INVENTED RECEIPT", "PAGE \(number) OF \(count)", ""]
          let items = (1...9).map { "SAMPLE ITEM \($0)" }
          ((lines + items).joined(separator: "\n\n") as NSString).draw(
            in: CGRect(x: 32, y: 32, width: 336, height: 520),
            withAttributes: [.font: UIFont.monospacedSystemFont(ofSize: 17, weight: .regular)])
        }
      }
    }
  }
#endif
