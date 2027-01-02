import AVFoundation
import SwiftUI
import VisionKit

/// Shown where there is room for it to scroll, never over the list.
struct ScanningTip: View {
  var body: some View {
    Text("One receipt at a time. Scan a long one from top to bottom, without overlap.")
  }
}

/// The app's one primary action, with what can stop the camera from opening.
struct ScanButton: View {
  let model: ShelfModel

  @State private var isScanning = false
  @State private var trouble: Trouble?
  @Environment(\.openURL) private var openURL

  private enum Trouble {
    case notAllowed
    case noCamera
    case failed

    var title: LocalizedStringKey {
      switch self {
      case .notAllowed: "Receipts can't use the camera"
      case .noCamera: "This device can't scan"
      case .failed: "The scan didn't finish"
      }
    }

    var message: LocalizedStringKey {
      switch self {
      case .notAllowed: "Allow the camera for Receipts in Settings, then scan again."
      case .noCamera: "Scanning needs an iPhone's camera."
      case .failed: "Nothing was saved. Scan the receipt again."
      }
    }
  }

  var body: some View {
    Group {
      Button {
        scan()
      } label: {
        Group {
          if model.isSaving {
            ProgressView().accessibilityLabel("Saving the scan")
          } else {
            Label("Scan a receipt", systemImage: "doc.viewfinder")
          }
        }
        .foregroundStyle(.onAccent)
        .frame(maxWidth: .infinity, minHeight: 32)
      }
      .buttonStyle(.borderedProminent)
      .controlSize(.large)
      .disabled(model.isSaving)
    }
    .padding()
    .background(.bar)
    .onChange(of: model.wantsScan) {
      guard model.wantsScan else { return }
      model.wantsScan = false
      scan()
    }
    .fullScreenCover(isPresented: $isScanning) {
      ScannerView { outcome in
        isScanning = false
        switch outcome {
        case .scanned(let scan):
          let kept = ShelfModel.Scan(pageCount: scan.pageCount, scannedAt: .now) { index in
            try autoreleasepool {
              // A full-size page is tens of megabytes until it is written as JPEG.
              let page = scan.imageOfPage(at: index).jpegData(compressionQuality: 0.95)
              guard let page else { throw CocoaError(.fileWriteUnknown) }
              return page
            }
          }
          Task { await model.keep(kept) }
        case .cancelled: model.scanEnds()
        case .failed:
          model.scanEnds()
          trouble = .failed
        }
      }
      .ignoresSafeArea()
    }
    .alert(
      trouble?.title ?? "",
      isPresented: Binding {
        trouble != nil
      } set: { _ in
        trouble = nil
      },
      presenting: trouble
    ) { trouble in
      if trouble == .notAllowed, let settings = URL(string: UIApplication.openSettingsURLString) {
        Button("Open Settings") { openURL(settings) }
      }
      Button("OK", role: .cancel) {}
    } message: {
      Text($0.message)
    }
  }

  private func scan() {
    #if DEBUG
      if SampleReceipts.areShown {
        model.scanStarts()
        let pages = SampleReceipts.pages(3)
        Task {
          try? await Task.sleep(for: .seconds(2))  // a real scan leaves time for a position
          await model.keep(.init(pageCount: 3, scannedAt: .now) { pages[$0] })
        }
        return
      }
    #endif
    guard VNDocumentCameraViewController.isSupported else {
      trouble = .noCamera
      return
    }
    Task {
      // Asked before the scanner opens, so that a refusal doesn't leave it up and dark.
      guard await AVCaptureDevice.requestAccess(for: .video) else {
        trouble = .notAllowed
        return
      }
      model.scanStarts()
      isScanning = true
    }
  }
}
