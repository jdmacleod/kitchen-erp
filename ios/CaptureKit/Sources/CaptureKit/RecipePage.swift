import CoreGraphics
import CoreText
import Foundation

/// A shared recipe as a PDF, to print or keep.
public struct RecipePage {
  public enum Paper: Sendable {
    case letter
    case a4

    /// What the region's printers hold.
    public static func usual(in locale: Locale = .current) -> Paper {
      ["US", "CA", "MX", "PH", "CL", "CO"].contains(locale.region?.identifier) ? .letter : .a4
    }

    var size: CGSize {
      switch self {
      case .letter: CGSize(width: 612, height: 792)
      case .a4: CGSize(width: 595, height: 842)
      }
    }
  }

  private static let margin: CGFloat = 54

  /// "Glowworm Noodles.pdf", which is all its receiver sees of where it came from.
  public static func fileName(for title: String) -> String {
    let safe = title.map { $0.isLetter || $0.isNumber || " -',".contains($0) ? $0 : " " }
    let words = String(safe).split(separator: " ").joined(separator: " ").prefix(80)
    return (words.isEmpty ? "Recipe" : String(words)) + ".pdf"
  }

  /// Nil only if the system won't make a PDF.
  public static func pdf(
    of recipe: SharedRecipe, askingFor wantsToBuy: Bool = false, on paper: Paper = .usual()
  ) -> Data? {
    let data = NSMutableData()
    var box = CGRect(origin: .zero, size: paper.size)
    guard let consumer = CGDataConsumer(data: data),
      let context = CGContext(
        consumer: consumer, mediaBox: &box,
        [kCGPDFContextTitle: recipe.title] as CFDictionary)
    else { return nil }
    let text = words(recipe.paragraphs(askingFor: wantsToBuy))
    let setter = CTFramesetterCreateWithAttributedString(text)
    let area = CGPath(rect: box.insetBy(dx: margin, dy: margin), transform: nil)
    var start = 0
    while start < CFAttributedStringGetLength(text) {
      let frame = CTFramesetterCreateFrame(setter, CFRange(location: start, length: 0), area, nil)
      let fitted = CTFrameGetVisibleStringRange(frame).length
      guard fitted > 0 else { return nil }
      context.beginPDFPage(nil)
      CTFrameDraw(frame, context)
      context.endPDFPage()
      start += fitted
    }
    context.closePDF()
    return data as Data
  }

  private static func words(_ paragraphs: [SharedRecipe.Paragraph]) -> CFAttributedString {
    let all = NSMutableAttributedString()
    for (place, paragraph) in paragraphs.enumerated() {
      let look = Look(paragraph.kind, isFirst: place == 0)
      let words = SharedRecipe.mark(paragraph.kind) + paragraph.text + "\n"
      all.append(
        NSAttributedString(
          string: words,
          attributes: [
            NSAttributedString.Key(kCTFontAttributeName as String): look.font,
            NSAttributedString.Key(kCTParagraphStyleAttributeName as String): look.style,
          ]))
    }
    return all
  }

  private struct Look {
    let font: CTFont
    let style: CTParagraphStyle

    init(_ kind: SharedRecipe.Kind, isFirst: Bool) {
      let (size, isBold, before, indent): (CGFloat, Bool, CGFloat, CGFloat) =
        switch kind {
        case .opening: (13, false, 0, 0)
        case .title: (22, true, 26, 0)
        case .facts: (12, false, 2, 0)
        case .heading: (14, true, 16, 0)
        case .ingredient: (12, false, 3, 10)
        case .step, .note: (12, false, 7, 18)
        case .credit: (11, false, 10, 0)
        }
      font =
        CTFontCreateUIFontForLanguage(isBold ? .emphasizedSystem : .system, size, nil)
        ?? CTFontCreateWithName("Helvetica" as CFString, size, nil)
      var (gap, hanging, leading) = (isFirst ? 0 : before, indent, CGFloat(2))
      style = withUnsafePointer(to: &gap) { gap in
        withUnsafePointer(to: &hanging) { hanging in
          withUnsafePointer(to: &leading) { leading in
            let width = MemoryLayout<CGFloat>.size
            return CTParagraphStyleCreate(
              [
                CTParagraphStyleSetting(
                  spec: .paragraphSpacingBefore, valueSize: width, value: gap),
                CTParagraphStyleSetting(spec: .headIndent, valueSize: width, value: hanging),
                CTParagraphStyleSetting(
                  spec: .lineSpacingAdjustment, valueSize: width, value: leading),
              ], 3)
          }
        }
      }
    }
  }
}
