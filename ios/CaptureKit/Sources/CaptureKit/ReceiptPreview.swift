import CoreGraphics
import Foundation
import ImageIO

/// A receipt's image made small enough to show. A joined one can be 65,000 pixels tall,
/// several times what the screen's own drawing accepts.
public enum ReceiptPreview {
  public static func make(from image: Data, longestSide: Int = 8000) -> CGImage? {
    guard let source = CGImageSourceCreateWithData(image as CFData, nil) else { return nil }
    let options: [CFString: Any] = [
      kCGImageSourceCreateThumbnailFromImageAlways: true,
      kCGImageSourceShouldCacheImmediately: true,
      kCGImageSourceThumbnailMaxPixelSize: longestSide,
    ]
    return CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
  }
}
