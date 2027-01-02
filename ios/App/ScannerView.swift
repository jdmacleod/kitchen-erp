import SwiftUI
import VisionKit

/// The system's document camera, the one Notes uses. One session is one receipt.
struct ScannerView: UIViewControllerRepresentable {
  enum Outcome {
    case scanned(VNDocumentCameraScan)
    case cancelled
    case failed
  }

  let onDone: (Outcome) -> Void

  func makeCoordinator() -> Coordinator { Coordinator(onDone: onDone) }

  func makeUIViewController(context: Context) -> VNDocumentCameraViewController {
    let camera = VNDocumentCameraViewController()
    camera.delegate = context.coordinator
    return camera
  }

  func updateUIViewController(_ camera: VNDocumentCameraViewController, context: Context) {}

  @MainActor
  final class Coordinator: NSObject, @MainActor VNDocumentCameraViewControllerDelegate {
    private let onDone: (Outcome) -> Void

    init(onDone: @escaping (Outcome) -> Void) { self.onDone = onDone }

    func documentCameraViewController(
      _ controller: VNDocumentCameraViewController, didFinishWith scan: VNDocumentCameraScan
    ) {
      onDone(scan.pageCount == 0 ? .cancelled : .scanned(scan))
    }

    func documentCameraViewControllerDidCancel(_ controller: VNDocumentCameraViewController) {
      onDone(.cancelled)
    }

    func documentCameraViewController(
      _ controller: VNDocumentCameraViewController, didFailWithError error: any Error
    ) {
      onDone(.failed)
    }
  }
}
