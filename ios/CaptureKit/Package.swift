// swift-tools-version: 6.2
import PackageDescription

// Everything the app decides, with no screens in it, so that `swift test` covers it on
// a Mac without a simulator. macOS is listed for those tests only.
let package = Package(
  name: "CaptureKit",
  platforms: [.iOS(.v26), .macOS(.v26)],
  products: [.library(name: "CaptureKit", targets: ["CaptureKit"])],
  targets: [
    .target(name: "CaptureKit"),
    .testTarget(name: "CaptureKitTests", dependencies: ["CaptureKit"]),
  ],
  swiftLanguageModes: [.v6]
)
