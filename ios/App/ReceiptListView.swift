import CaptureKit
import SwiftUI

/// The app's first screen: what is on this phone, newest first.
struct ReceiptListView: View {
  @Bindable var model: ShelfModel
  @State private var opened: Receipt?

  var body: some View {
    NavigationStack {
      content
        .navigationTitle("Receipts")
        .safeAreaInset(edge: .bottom) {
          if model.phase == .open { ScanButton(model: model) }
        }
    }
    .sheet(item: $model.justScanned) { ReceiptEditor(model: model, receipt: $0, isNew: true) }
    .sheet(item: $opened) { ReceiptEditor(model: model, receipt: $0, isNew: false) }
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
      }
    case .open:
      list
    }
  }

  private var isEmpty: Bool {
    model.shelf == Shelf() && model.recovery == Recovery()
  }

  private var list: some View {
    List {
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
              opened = receipt
            } label: {
              ReceiptRow(receipt: receipt)
            }
            .buttonStyle(.plain)
          }
        } header: {
          Text("^[\(model.shelf.receipts.count) receipt](inflect: true) only on this phone")
            .textCase(nil)
            .foregroundStyle(.caption)
        } footer: {
          ScanningTip().foregroundStyle(.caption)
        }
      }
    }
  }
}

private struct ReceiptRow: View {
  let receipt: Receipt

  var body: some View {
    VStack(alignment: .leading, spacing: 2) {
      Text(receipt.store?.name ?? "Unknown store")
        .font(.headline)
      Text(receipt.name)
        .font(.subheadline)
        .foregroundStyle(.caption)
      if receipt.pageCount > 1 {
        Text("\(receipt.pageCount) pages")
          .font(.subheadline)
          .foregroundStyle(.caption)
      }
    }
    .frame(maxWidth: .infinity, alignment: .leading)
    .contentShape(.rect)
    .accessibilityElement(children: .combine)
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
