import CoreGraphics
import Foundation
import ImageIO
import Testing
import UniformTypeIdentifiers

@testable import CaptureKit

private enum Ink: CaseIterable {
  case red, green, blue, white

  var color: CGColor {
    switch self {
    case .red: CGColor(srgbRed: 1, green: 0, blue: 0, alpha: 1)
    case .green: CGColor(srgbRed: 0, green: 1, blue: 0, alpha: 1)
    case .blue: CGColor(srgbRed: 0, green: 0, blue: 1, alpha: 1)
    case .white: CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 1)
    }
  }
}

/// A page with a coloured top half over a white one once it is turned upright.
private func page(
  _ ink: Ink, width: Int, height: Int, orientation: Int = 1, noise: Bool = false
) throws -> Data {
  let space = try #require(CGColorSpace(name: CGColorSpace.sRGB))
  let canvas = try #require(
    CGContext(
      data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
      space: space, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
  canvas.setFillColor(Ink.white.color)
  canvas.fill(CGRect(x: 0, y: 0, width: width, height: height))
  canvas.setFillColor(ink.color)
  // Where the upright page's top half falls in the stored picture, measured from its foot.
  let topHalf =
    switch orientation {
    case 3: CGRect(x: 0, y: 0, width: width, height: height / 2)
    case 6: CGRect(x: 0, y: 0, width: width / 2, height: height)
    case 8: CGRect(x: width / 2, y: 0, width: width / 2, height: height)
    default: CGRect(x: 0, y: height / 2, width: width, height: height - height / 2)
    }
  canvas.fill(topHalf)
  if noise, let bytes = canvas.data {
    var generator = SystemRandomNumberGenerator()
    for offset in 0..<(canvas.bytesPerRow * height) {
      bytes.storeBytes(
        of: UInt8.random(in: 0...255, using: &generator), toByteOffset: offset, as: UInt8.self)
    }
  }
  let data = NSMutableData()
  let file = try #require(
    CGImageDestinationCreateWithData(data, UTType.jpeg.identifier as CFString, 1, nil))
  let facts: [CFString: Any] = [
    kCGImagePropertyOrientation: orientation,
    kCGImagePropertyExifDictionary: [kCGImagePropertyExifUserComment: "invented note"],
  ]
  CGImageDestinationAddImage(file, try #require(canvas.makeImage()), facts as CFDictionary)
  #expect(CGImageDestinationFinalize(file))
  return data as Data
}

/// A joined image opened again, to ask what is where.
private struct Opened {
  let width: Int
  let height: Int
  let facts: [CFString: Any]
  private let pixels: [UInt8]

  init(_ data: Data) throws {
    let source = try #require(CGImageSourceCreateWithData(data as CFData, nil))
    let image = try #require(CGImageSourceCreateImageAtIndex(source, 0, nil))
    facts = try #require(CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any])
    width = image.width
    height = image.height
    var bytes = [UInt8](repeating: 0, count: width * height * 4)
    let space = try #require(CGColorSpace(name: CGColorSpace.sRGB))
    try bytes.withUnsafeMutableBytes { buffer in
      let canvas = try #require(
        CGContext(
          data: buffer.baseAddress, width: image.width, height: image.height, bitsPerComponent: 8,
          bytesPerRow: image.width * 4, space: space,
          bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
      canvas.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
    }
    pixels = bytes
  }

  /// The ink in the middle of the row `part` of the way down.
  func ink(at part: Double) -> Ink? {
    let start = (Int(part * Double(height)) * width + width / 2) * 4
    let bright = pixels[start..<(start + 3)].map { $0 > 128 }
    switch bright {
    case [true, false, false]: return .red
    case [false, true, false]: return .green
    case [false, false, true]: return .blue
    case [true, true, true]: return .white
    default: return nil
    }
  }
}

@Suite struct PageJoinerTests {
  /// 6B.4
  @Test func threePagesAreStackedInOrder() throws {
    let pages = try [Ink.red, .green, .blue].map { try page($0, width: 300, height: 400) }
    let joined = try Opened(PageJoiner.join(pages))
    #expect(joined.width == 300 && joined.height == 1200)
    let inks = (0..<6).map { joined.ink(at: (Double($0) + 0.5) / 6) }
    #expect(inks == [.red, .white, .green, .white, .blue, .white])
  }

  @Test func pagesAreBroughtToTheWidestWidth() throws {
    let joined = try Opened(
      PageJoiner.join([page(.red, width: 200, height: 300), page(.blue, width: 400, height: 200)]))
    #expect(joined.width == 400 && joined.height == 800)
    #expect(joined.ink(at: 0.2) == .red && joined.ink(at: 0.8) == .blue)
  }

  /// Stored on its side, with a mark saying which way is up.
  @Test(arguments: [(1, 300, 400), (3, 300, 400), (6, 400, 300), (8, 400, 300)])
  func everyPageComesOutUpright(orientation: Int, width: Int, height: Int) throws {
    let stored = try page(.red, width: width, height: height, orientation: orientation)
    let joined = try Opened(PageJoiner.join([stored, stored]))
    #expect(joined.width == 300 && joined.height == 800)
    #expect((0..<4).map { joined.ink(at: (Double($0) + 0.5) / 4) } == [.red, .white, .red, .white])
    #expect(joined.facts[kCGImagePropertyOrientation] as? Int ?? 1 == 1)
  }

  @Test func aLongReceiptIsShrunkToTheLimits() throws {
    let pages = try [Ink.red, .green, .blue].map { try page($0, width: 300, height: 401) }
    var limits = PageJoiner.Limits(readableWidth: 50)
    limits.pixels = 90_000
    let small = try Opened(PageJoiner.join(pages, limits: limits))
    #expect(small.width * small.height <= 90_000 && small.width > 140)
    #expect(small.ink(at: 0.08) == .red && small.ink(at: 0.75) == .blue)
    limits.height = 500
    #expect(try Opened(PageJoiner.join(pages, limits: limits)).height <= 500)
  }

  /// Noise hardly compresses, so quality and then size have to give.
  @Test func theFileStaysWithinItsLimit() throws {
    let noisy = try page(.red, width: 300, height: 400, noise: true)
    let limits = PageJoiner.Limits(bytes: 40_000, readableWidth: 50)
    let joined = try PageJoiner.join([noisy, noisy], limits: limits)
    #expect(joined.count <= 40_000)
    #expect(try Opened(joined).width < 300)
  }

  @Test func tooLongIsSaidRatherThanMadeUnreadable() throws {
    let pages = try Array(repeating: page(.red, width: 900, height: 900), count: 3)
    let limits = PageJoiner.Limits(pixels: 1_000_000)
    #expect(throws: JoinError.tooLong) { try PageJoiner.join(pages, limits: limits) }
  }

  /// A small scan is kept as it is: only shrinking is refused.
  @Test func aNarrowPageIsNotTooLong() throws {
    #expect(try Opened(PageJoiner.join([page(.red, width: 120, height: 900)])).width == 120)
  }

  @Test func badPagesAreNamed() throws {
    #expect(throws: JoinError.noPages) { try PageJoiner.join([]) }
    let good = try page(.red, width: 30, height: 40)
    #expect(throws: JoinError.unreadablePage(2)) {
      try PageJoiner.join([good, Data("not a picture".utf8)])
    }
  }

  /// A long receipt is shown as sharp as a short one, in strips that lose nothing.
  @Test func aPreviewKeepsItsWidthHoweverLong() throws {
    let pages = try Array(repeating: page(.red, width: 300, height: 4000), count: 3)
    let strips = ReceiptPreview.make(
      from: try PageJoiner.join(pages), width: 150, stripHeight: 2500)
    #expect(strips.map(\.width) == [150, 150, 150])
    #expect(strips.map(\.height) == [2500, 2500, 1000])
    #expect(ReceiptPreview.make(from: Data("not a picture".utf8)).isEmpty)
  }

  @Test func nothingIsCarriedOverFromThePages() throws {
    let joined = try PageJoiner.join([page(.red, width: 30, height: 40)])
    #expect(joined.range(of: Data("invented note".utf8)) == nil)
  }

  /// Twelve full-size scans, at the real limits.
  @Test func manyFullPagesFitTheServer() throws {
    let pages = try Array(repeating: page(.blue, width: 3000, height: 4000), count: 12)
    let data = try PageJoiner.join(pages)
    let joined = try Opened(data)
    #expect(data.count < 32 * 1024 * 1024 && joined.width * joined.height < 50_000_000)
    #expect(joined.width > 1600)
  }
}
