import Foundation

/// How a recipe's numbers are read, in the same words as the web page (6E.10).
public enum Amount {
  /// Each number of "0.3333333333" or "1–2" made readable; anything else as it is.
  public static func words(_ text: String) -> String {
    text.split(separator: "–", omittingEmptySubsequences: false)
      .map { number(String($0)) ?? String($0) }.joined(separator: "–")
  }

  /// "0.25" stays as the cook wrote it. Only a long repeating decimal, which a fraction
  /// became, is turned back into one.
  private static func number(_ text: String) -> String? {
    let text = text.trimmingCharacters(in: .whitespaces)
    guard text.wholeMatch(of: /\d+(\.\d+)?/) != nil,
      let value = Decimal(string: text, locale: posix)
    else { return nil }
    guard -value.exponent > 4 else { return plain(value) }
    let whole = rounded(value, 0, .down)
    let part = rounded(value - whole, 6)
    for (top, bottom) in fractions where part == rounded(Decimal(top) / Decimal(bottom), 6) {
      let fraction = "\(top)/\(bottom)"
      return whole == 0 ? fraction : "\(plain(whole)) \(fraction)"
    }
    // Never at the cost of a small amount becoming 0.
    let short = rounded(value, 3)
    return plain(short == 0 ? value : short)
  }

  private static let fractions = [
    (1, 8), (1, 6), (1, 4), (1, 3), (3, 8), (1, 2), (5, 8), (2, 3), (3, 4), (5, 6), (7, 8),
  ]

  private static let posix = Locale(identifier: "en_US_POSIX")

  private static func plain(_ value: Decimal) -> String {
    NSDecimalNumber(decimal: value).description(withLocale: posix)
  }

  private static func rounded(
    _ value: Decimal, _ places: Int, _ mode: NSDecimalNumber.RoundingMode = .plain
  ) -> Decimal {
    var value = value
    var result = Decimal()
    NSDecimalRound(&result, &value, places, mode)
    return result
  }
}
