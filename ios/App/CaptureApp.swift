import CaptureKit
import SwiftUI

@main
struct CaptureApp: App {
  @State private var model = ShelfModel(open: Self.openStore)
  @Environment(\.scenePhase) private var phase

  var body: some Scene {
    WindowGroup {
      TabView {
        Tab("Receipts", systemImage: "doc.text.viewfinder") { ReceiptListView(model: model) }
        Tab("Recipes", systemImage: "book") { RecipesView(model: model.recipes, sync: model.sync) }
      }
      // The asset catalogue's accent colour alone isn't picked up on iOS 26.
      .tint(Color(.accent))
      .task {
        SharedPage.clear()
        await model.appOpened()
      }
      .onChange(of: phase) { _, phase in
        switch phase {
        case .active: Task { await model.appReturned() }
        case .background: model.appLeft()
        default: break
        }
      }
    }
    .backgroundTask(.appRefresh(BackgroundRefresh.identifier)) { [model] in
      await model.refreshInBackground()
    }
  }

  private static func openStore() async throws -> ShelfModel.Contents {
    #if DEBUG
      if SampleReceipts.areShown {
        return try await SampleReceipts.contents()
      }
    #endif
    let root = URL.applicationSupportDirectory
    return .init(
      receipts: try ReceiptStore(root: root), stores: StoreList(root: root),
      kitchen: KitchenCopy(root: root))
  }
}
