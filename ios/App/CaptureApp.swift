import CaptureKit
import SwiftUI

@main
struct CaptureApp: App {
  @State private var model = ShelfModel(open: Self.openStore)

  var body: some Scene {
    WindowGroup {
      ReceiptListView(model: model)
        .task { await model.start() }
    }
  }

  private static func openStore() async throws -> ShelfModel.Contents {
    #if DEBUG
      if SampleReceipts.areShown {
        return try await SampleReceipts.contents()
      }
    #endif
    let root = URL.applicationSupportDirectory
    // Stores only help to name a receipt, so a list that can't be read never stops the app.
    let stores = (try? StoreList(root: root).read()) ?? []
    return .init(receipts: try ReceiptStore(root: root), stores: stores)
  }
}
