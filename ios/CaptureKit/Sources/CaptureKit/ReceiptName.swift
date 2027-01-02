import Foundation

/// A receipt's label, such as `2026-12-27-larkspur-market`. It helps a person find a
/// scan on the phone; the server is never sent it (docs/spec/19, Naming).
public enum ReceiptName {
  public static let unknownStore = "unknown-store"

  /// `day` is the date as the label shows it, `taken` the names already in use.
  public static func make(day: String, storeName: String?, taken: Set<String>) -> String {
    let base = "\(day)-\(storeName.map(slug) ?? unknownStore)"
    guard taken.contains(base) else { return base }
    var number = 2
    while taken.contains("\(base)-\(number)") { number += 1 }
    return "\(base)-\(number)"
  }

  /// The local date of a scan, `yyyy-MM-dd` whatever calendar or language the phone uses.
  public static func day(of moment: Date, in timeZone: TimeZone) -> String {
    moment.formatted(Date.ISO8601FormatStyle(timeZone: timeZone).year().month().day())
  }

  /// The start of a label's date, for a date picker. Nil when it is not a date.
  public static func date(ofDay day: String, in timeZone: TimeZone) -> Date? {
    try? Date.ISO8601FormatStyle(timeZone: timeZone).year().month().day().parse(day)
  }

  /// A store's name in lower case with hyphens. One with no letters or digits is unknown.
  static func slug(_ name: String) -> String {
    let plain = name.folding(
      options: [.diacriticInsensitive, .caseInsensitive, .widthInsensitive], locale: nil)
    let words =
      plain
      .filter { !"'’".contains($0) }  // "Joe's" is "joes", not "joe-s"
      .split { !($0.isLetter || $0.isNumber) }
    return words.isEmpty ? unknownStore : words.joined(separator: "-").lowercased()
  }
}
