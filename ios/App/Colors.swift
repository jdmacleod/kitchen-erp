import SwiftUI

extension ShapeStyle where Self == Color {
  /// Supporting text. The system's own secondary colour falls short of 4.5:1 on grey.
  static var caption: Color { .primary.opacity(0.72) }

  /// Text on a filled button: white on the dark green, black on dark mode's light one.
  static var onAccent: Color { Color(.systemBackground) }
}
