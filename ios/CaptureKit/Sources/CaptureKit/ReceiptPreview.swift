import CoreGraphics
import Foundation
import ImageIO

/// A receipt's image as the screen can show it. A joined one can be 65,000 pixels tall,
/// several times what can be drawn in one piece, so it comes as strips to stack.
public enum ReceiptPreview {
  /// `width` is about that of an iPhone's screen in pixels, so print is as sharp there as
  /// the screen allows, however long the receipt.
  public static func make(
    from image: Data, width: Int = 1200, stripHeight: Int = 4000
  ) -> [CGImage] {
    guard let source = CGImageSourceCreateWithData(image as CFData, nil),
      let facts = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
      let wide = facts[kCGImagePropertyPixelWidth] as? Int, wide > 0,
      let high = facts[kCGImagePropertyPixelHeight] as? Int
    else { return [] }
    let options: [CFString: Any] = [
      kCGImageSourceCreateThumbnailFromImageAlways: true,
      kCGImageSourceShouldCacheImmediately: true,
      kCGImageSourceThumbnailMaxPixelSize: max(wide, high) * min(width, wide) / wide,
    ]
    guard let whole = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
    else { return [] }
    return stride(from: 0, to: whole.height, by: stripHeight).compactMap { top in
      whole.cropping(
        to: CGRect(
          x: 0, y: top, width: whole.width, height: min(stripHeight, whole.height - top)))
    }
  }
}
