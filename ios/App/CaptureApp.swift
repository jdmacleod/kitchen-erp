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

  private static func openStore() async throws -> ReceiptStore {
    #if DEBUG
      if CommandLine.arguments.contains(SampleReceipts.argument) {
        return try await SampleReceipts.store()
      }
    #endif
    return try ReceiptStore(root: .applicationSupportDirectory)
  }
}
