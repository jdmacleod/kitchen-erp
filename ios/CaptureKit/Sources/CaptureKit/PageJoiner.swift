import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

/// Why pages could not be made into one image.
public enum JoinError: Error, Equatable, Sendable {
  case noPages
  /// Counted from 1, as the person scanned them.
  case unreadablePage(Int)
  /// Fitting this many pages would shrink the print past reading.
  case tooLong
  case failed
}

/// Makes a receipt's pages into the one upright image the server reads: all the same
/// width, stacked in the order they were scanned (docs/spec/19, Joining).
public enum PageJoiner {
  struct Limits: Sendable {
    /// A margin below the specification's limits of 32 MB, which is the most the server
    /// takes, and 50 megapixels.
    var bytes = 30 * 1024 * 1024
    var pixels = 45_000_000
    /// JPEG's own limit is 65,535, and common readers stop a little short of it.
    var height = 65_000
    /// Pages are never shrunk below this width.
    var readableWidth = 800
  }

  public static func join(_ pages: [Data]) throws(JoinError) -> Data {
    try join(pages, limits: Limits())
  }

  static func join(_ pages: [Data], limits: Limits) throws(JoinError) -> Data {
    guard !pages.isEmpty else { throw .noPages }
    var sources: [Page] = []
    for (index, data) in pages.enumerated() {
      guard let page = Page(data) else { throw .unreadablePage(index + 1) }
      sources.append(page)
    }
    // The widest page sets the width, so that no page loses detail to a narrower one.
    let widest = sources.map(\.width).max() ?? 0
    var width = fittingWidth(for: sources, widest: widest, limits: limits)
    while width >= min(widest, limits.readableWidth) {
      let image = try stack(sources, width: width)
      for quality in [0.9, 0.8, 0.7] {
        guard let data = encode(image, quality: quality) else { throw .failed }
        if data.count <= limits.bytes { return data }
      }
      width = width * 4 / 5
    }
    throw .tooLong
  }

  /// The largest width, up to the widest page's, at which the stack is within limits.
  private static func fittingWidth(for pages: [Page], widest: Int, limits: Limits) -> Int {
    let heightPerWidth = pages.reduce(0) { $0 + Double($1.height) / Double($1.width) }
    let byPixels = (Double(limits.pixels) / heightPerWidth).squareRoot()
    let byHeight = Double(limits.height) / heightPerWidth
    var width = min(widest, Int(min(byPixels, byHeight)))
    // Each page's height is rounded up, which can add a row per page.
    while width > 1 {
      let height = pages.reduce(0) { $0 + $1.height(at: width) }
      if height <= limits.height, height * width <= limits.pixels { break }
      width -= 1
    }
    return width
  }

  private static func stack(_ pages: [Page], width: Int) throws(JoinError) -> CGImage {
    let height = pages.reduce(0) { $0 + $1.height(at: width) }
    guard let space = CGColorSpace(name: CGColorSpace.sRGB),
      let canvas = CGContext(
        data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
        space: space, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
    else { throw .failed }
    canvas.interpolationQuality = .high
    canvas.setFillColor(CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 1))
    canvas.fill(CGRect(x: 0, y: 0, width: width, height: height))
    var bottom = height  // the canvas counts up from its foot
    for (index, page) in pages.enumerated() {
      let pageHeight = page.height(at: width)
      bottom -= pageHeight
      // One page at a time is held in memory at the size it is drawn.
      let drawn: Bool = autoreleasepool {
        guard let image = page.image(fitting: max(width, pageHeight)) else { return false }
        canvas.draw(image, in: CGRect(x: 0, y: bottom, width: width, height: pageHeight))
        return true
      }
      guard drawn else { throw .unreadablePage(index + 1) }
    }
    guard let image = canvas.makeImage() else { throw .failed }
    return image
  }

  /// Writes the picture alone: nothing from the pages' metadata is carried over.
  private static func encode(_ image: CGImage, quality: Double) -> Data? {
    let data = NSMutableData()
    guard
      let file = CGImageDestinationCreateWithData(
        data, UTType.jpeg.identifier as CFString, 1, nil)
    else { return nil }
    let options = [kCGImageDestinationLossyCompressionQuality: quality] as CFDictionary
    CGImageDestinationAddImage(file, image, options)
    return CGImageDestinationFinalize(file) ? data as Data : nil
  }
}

/// One page, measured the way up it is meant to be seen.
private struct Page {
  let source: CGImageSource
  let width: Int
  let height: Int

  init?(_ data: Data) {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil),
      let facts = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
      let wide = facts[kCGImagePropertyPixelWidth] as? Int, wide > 0,
      let high = facts[kCGImagePropertyPixelHeight] as? Int, high > 0
    else { return nil }
    // Orientations 5 to 8 are stored lying on their side.
    let onItsSide = (facts[kCGImagePropertyOrientation] as? Int ?? 1) >= 5
    self.source = source
    width = onItsSide ? high : wide
    height = onItsSide ? wide : high
  }

  func height(at width: Int) -> Int {
    (height * width + self.width - 1) / self.width
  }

  /// The page turned upright, its longer side no more than `side`.
  func image(fitting side: Int) -> CGImage? {
    let options: [CFString: Any] = [
      kCGImageSourceCreateThumbnailFromImageAlways: true,
      kCGImageSourceCreateThumbnailWithTransform: true,
      kCGImageSourceShouldCacheImmediately: true,
      kCGImageSourceThumbnailMaxPixelSize: side,
    ]
    return CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
  }
}
