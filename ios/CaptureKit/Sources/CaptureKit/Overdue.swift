import Foundation

extension Shelf {
  /// Being out for a day or two is normal, and a weekend away too.
  static let patience: TimeInterval = 3 * 24 * 3600

  /// Since when the server has been out of reach, once receipts have waited for it longer
  /// than being out explains. Nil before that, and always with nothing waiting.
  ///
  /// A receipt scanned yesterday hasn't waited long, however long ago the last contact was:
  /// it may be the end of a holiday.
  public func overdue(lastReached: Date?, at now: Date) -> Date? {
    guard let scanned = receipts.filter({ $0.state == .waiting }).map(\.scannedAt).min()
    else { return nil }
    let since = max(scanned, lastReached ?? scanned)
    return now.timeIntervalSince(since) >= Self.patience ? lastReached ?? scanned : nil
  }
}
