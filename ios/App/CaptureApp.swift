import CaptureKit
import SwiftUI

@main
struct CaptureApp: App {
  @State private var model = ShelfModel(open: Self.openStore)
  @Environment(\.scenePhase) private var phase

  var body: some Scene {
    WindowGroup {
      ReceiptListView(model: model)
        .task {
          await model.start()
          await model.sync.sync()
        }
        .onChange(of: phase) { _, phase in
          switch phase {
          case .active: Task { await model.sync.sync() }
          case .background: model.sync.appLeft()
          default: break
          }
        }
    }
  }

  private static func openStore() async throws -> ShelfModel.Contents {
    #if DEBUG
      if SampleReceipts.areShown {
        return try await SampleReceipts.contents()
      }
    #endif
    let root = URL.applicationSupportDirectory
    return .init(receipts: try ReceiptStore(root: root), stores: StoreList(root: root))
  }
}
