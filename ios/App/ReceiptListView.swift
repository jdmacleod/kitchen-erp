import CaptureKit
import SwiftUI

/// The app's first screen: what is on this phone, newest first.
struct ReceiptListView: View {
  @Bindable var model: ShelfModel
  @State private var isShowingSettings = false
  @State private var isChecking = false
  /// What to open once the sheet in front has closed: two can't be up at once.
  @State private var wantsIntroduction = false
  @State private var wantsScan = false

  var body: some View {
    NavigationStack {
      content
        .navigationTitle("Receipts")
        .toolbar {
          if model.phase == .open {
            if model.sync.connection != nil {
              ToolbarItem(placement: .topBarTrailing) { syncButton }
            }
            ToolbarItem(placement: .topBarTrailing) {
              Button("Settings", systemImage: "gearshape") { isShowingSettings = true }
            }
          }
        }
        .safeAreaInset(edge: .bottom) {
          if model.phase == .open { ScanButton(model: model) }
        }
    }
    .sheet(item: $model.justScanned, onDismiss: sendNow) {
      ReceiptEditor(model: model, receipt: $0, isNew: true)
    }
    .sheet(item: $model.opened, onDismiss: sendNow) {
      ReceiptEditor(model: model, receipt: $0, isNew: false)
    }
    .sheet(isPresented: $isShowingSettings) {
      model.isIntroducing = wantsIntroduction
      wantsIntroduction = false
    } content: {
      SettingsView(model: model) { wantsIntroduction = true }
    }
    .sheet(isPresented: $isChecking) {
      NavigationStack {
        CheckView(sync: model.sync)
          .toolbar {
            ToolbarItem(placement: .confirmationAction) { Button("Done") { isChecking = false } }
          }
      }
    }
    .sheet(isPresented: $model.isIntroducing) {
      model.introduced()
      model.wantsScan = wantsScan
      wantsScan = false
    } content: {
      Introduction(model: model) { scan in
        wantsScan = scan
        model.isIntroducing = false
      }
    }
    .alert(
      "The scan wasn't saved",
      isPresented: Binding {
        model.problem != nil
      } set: { _ in
        model.problem = nil
      },
      presenting: model.problem
    ) { problem in
      if problem.reason != .tooLong {
        Button("Try again") { Task { await model.keep(problem.scan) } }
      }
      Button("Discard scan", role: .destructive) {}
    } message: {
      Text(Self.explain($0.reason))
    }
  }

  private func sendNow() {
    Task { await model.sync.sync() }
  }

  @ViewBuilder private var syncButton: some View {
    if model.sync.isSyncing {
      ProgressView().accessibilityLabel("Syncing")
    } else {
      Button("Sync now", systemImage: "arrow.triangle.2.circlepath", action: sendNow)
    }
  }

  private static func explain(_ reason: SaveError) -> LocalizedStringKey {
    switch reason {
    case .diskFull: "This phone is full. Free up some space, then try again."
    case .tooLong: "It's too long to stay readable as one image. Scan it as two receipts."
    case .noPages, .failed: "Something went wrong while saving it. Try again."
    }
  }

  @ViewBuilder private var content: some View {
    switch model.phase {
    case .opening:
      ProgressView()
    case .unreadable:
      ContentUnavailableView {
        Label("Can't open your receipts", systemImage: "exclamationmark.triangle")
      } description: {
        Text("Nothing was deleted. Unlock the phone, then try again.")
      } actions: {
        Button("Try again") { Task { await model.start() } }
      }
    case .open where isEmpty:
      ContentUnavailableView {
        Label("No receipts yet", systemImage: "doc.text.viewfinder")
      } description: {
        Text("Receipts you scan are kept here.")
        ScanningTip()
      } actions: {
        if model.sync.connection == nil {
          Button {
            isShowingSettings = true
          } label: {
            Text("Connect to your server").frame(minHeight: 44).contentShape(.rect)
          }
        }
      }
    case .open:
      list
    }
  }

  private var isEmpty: Bool {
    model.shelf == Shelf() && model.recovery == Recovery()
  }

  /// How many are only here is always in view, with what sending is waiting for.
  private var header: some View {
    let unsent = model.shelf.unsentCount
    return VStack(alignment: .leading) {
      if unsent == 0 {
        Text("All on the server")
      } else {
        Text("^[\(unsent) receipt](inflect: true) only on this phone")
      }
      if let trouble = model.sync.trouble, !model.sync.isSyncing {
        if let since = model.overdueSince {
          Text(
            "Your server hasn't been reached since \(since, format: .dateTime.day().month(.wide)). If this phone is at home, something may be wrong."
          )
          .font(.subheadline)
          checkButton
        } else {
          Text(trouble.summary(model.sync.absence)).font(.subheadline)
          // Being out needs no checking.
          if trouble != .unreachable || model.sync.absence == .notAllowed { checkButton }
        }
      }
    }
  }

  private var checkButton: some View {
    Button {
      isChecking = true
    } label: {
      Text("Check connection").font(.subheadline).foregroundStyle(Color(.accent))
        .frame(minHeight: 44).contentShape(.rect)
    }
  }

  private var list: some View {
    List {
      if model.sync.connection == nil {
        Section {
          Button("Connect to your server", systemImage: "server.rack") { isShowingSettings = true }
        } footer: {
          Text("Until then, receipts are kept only here.").foregroundStyle(.caption)
        }
      }
      if model.canOfferCount {
        Section {
          Text("Show how many receipts are still waiting on the app's icon?")
          Button("Show the count") { Task { await model.showCount() } }
          Button("No thanks") { model.declineCount() }
        } footer: {
          Text("iOS calls this a notification and will ask. Receipts sends no others.")
            .foregroundStyle(.caption)
        }
      }
      if model.recovery != Recovery() {
        Section {
          RecoveryNotice(recovery: model.recovery) {
            Task { await model.acknowledgeRecovery() }
          }
        }
      }
      if !model.shelf.damaged.isEmpty {
        Section {
          Label {
            Text("^[\(model.shelf.damaged.count) receipt](inflect: true) can't be read")
            Text("Files are missing or changed. Scan again if you still have the paper.")
          } icon: {
            Image(systemName: "exclamationmark.triangle")
          }
        }
      }
      if !model.shelf.receipts.isEmpty {
        Section {
          ForEach(model.shelf.receipts) { receipt in
            Button {
              model.opened = receipt
            } label: {
              ReceiptRow(receipt: receipt, isSending: model.sync.sending == receipt.id)
            }
            .buttonStyle(.plain)
          }
        } header: {
          header.textCase(nil).foregroundStyle(.caption)
        } footer: {
          ScanningTip().foregroundStyle(.caption)
        }
      }
    }
  }
}

private struct ReceiptRow: View {
  let receipt: Receipt
  let isSending: Bool

  var body: some View {
    VStack(alignment: .leading, spacing: 2) {
      Text(receipt.store?.name ?? "Unknown store")
        .font(.headline)
      Text(receipt.name)
        .font(.subheadline)
        .foregroundStyle(.caption)
      Label(words, systemImage: symbol)
        .font(.subheadline)
        .foregroundStyle(.caption)
    }
    .frame(maxWidth: .infinity, alignment: .leading)
    .contentShape(.rect)
    .accessibilityElement(children: .combine)
  }

  private var words: LocalizedStringKey {
    receipt.isStoreDropped
      ? "On the server, check its store" : receipt.state.words(isSending: isSending)
  }

  private var symbol: String {
    if isSending { return "arrow.up.circle" }
    return switch receipt.state {
    case .waiting: "iphone"
    case .onServer: "checkmark.circle"
    case .needsAttention: "exclamationmark.triangle"
    }
  }
}

extension Receipt.State {
  func words(isSending: Bool) -> LocalizedStringKey {
    if isSending { return "Sending" }
    return switch self {
    case .waiting: "Waiting to sync"
    case .onServer: "On the server"
    case .needsAttention: "Needs attention"
    }
  }
}

extension RefusalReason {
  var advice: LocalizedStringKey {
    switch self {
    case .tooLarge: "The server says this image is too large. Scan it again as two receipts."
    case .notAnImage: "The server couldn't accept this image. Scan the receipt again."
    case .invalid: "The server couldn't accept this receipt. Check the store, then try again."
    }
  }
}

private struct RecoveryNotice: View {
  let recovery: Recovery
  let onDone: () -> Void

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      if !recovery.recovered.isEmpty {
        Label(
          "^[\(recovery.recovered.count) receipt](inflect: true) recovered after the app closed early",
          systemImage: "checkmark.circle")
      }
      if !recovery.incomplete.isEmpty {
        Label(
          "^[\(recovery.incomplete.count) scan](inflect: true) couldn't be saved. Scan again if you still have the paper.",
          systemImage: "exclamationmark.triangle")
      }
      if !recovery.waiting.isEmpty {
        Label(
          "^[\(recovery.waiting.count) saved scan](inflect: true) can't be listed yet. Free up space on this phone, then open the app again.",
          systemImage: "clock")
      }
      Button("OK", action: onDone)
        .buttonStyle(.borderless)
        .frame(minWidth: 44, minHeight: 44)
    }
  }
}
