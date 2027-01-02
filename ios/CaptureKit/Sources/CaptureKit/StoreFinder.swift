import CoreLocation

/// Where the phone was when a receipt was scanned. Used on the phone and then forgotten,
/// unless the person says the store is a new one (docs/spec/19, Decisions).
public struct Fix: Equatable, Sendable {
  public let latitude: Double
  public let longitude: Double
  /// The radius, in metres, the phone is probably within. Negative means no position.
  public let accuracy: Double
  public let takenAt: Date

  public init(latitude: Double, longitude: Double, accuracy: Double, takenAt: Date) {
    self.latitude = latitude
    self.longitude = longitude
    self.accuracy = accuracy
    self.takenAt = takenAt
  }
}

/// A store and how far away it is, in metres.
public struct NearbyStore: Equatable, Identifiable, Sendable {
  public let store: Store
  public let distance: Double
  public var id: UUID { store.id }
}

/// What a fix says about the stores around it.
public struct Nearby: Equatable, Sendable {
  /// The one store the receipt can be filed under without asking. Nil when it could be
  /// another, as at a market with several stalls.
  public var suggested: Store?
  /// The nearest few, nearest first, to choose from.
  public var nearest: [NearbyStore]

  public init(suggested: Store? = nil, nearest: [NearbyStore] = []) {
    self.suggested = suggested
    self.nearest = nearest
  }
}

public enum StoreFinder {
  // Starting values, to be tuned on real use (docs/spec/19, Naming).
  static let range = 150.0
  static let goodAccuracy = 65.0
  static let clearLead = 75.0
  /// An older fix may be from the last stop.
  static let freshness: TimeInterval = 120
  static let offered = 5
  /// A pin put by a rougher fix would be a guess, so the person places it instead.
  static let pinAccuracy = 200.0

  /// Sure enough of the place to suggest a store by it.
  public static func isGood(_ fix: Fix) -> Bool {
    (0...goodAccuracy).contains(fix.accuracy)
  }

  /// Good enough to say where a new store is.
  static func canPlace(_ fix: Fix, at moment: Date) -> Bool {
    (0...pinAccuracy).contains(fix.accuracy) && moment.timeIntervalSince(fix.takenAt) <= freshness
  }

  /// Looks around `fix`, for a scan begun at `moment`.
  public static func look(around fix: Fix, at moment: Date, in stores: [Store]) -> Nearby {
    guard fix.accuracy >= 0, moment.timeIntervalSince(fix.takenAt) <= freshness else {
      return Nearby()
    }
    let here = CLLocation(latitude: fix.latitude, longitude: fix.longitude)
    let ranked =
      stores
      .map { store in
        let there = CLLocation(latitude: store.latitude, longitude: store.longitude)
        return NearbyStore(store: store, distance: here.distance(from: there))
      }
      .sorted { ($0.distance, $0.id.uuidString) < ($1.distance, $1.id.uuidString) }
    var found = Nearby(nearest: Array(ranked.prefix(offered)))
    if let first = ranked.first, first.distance <= range, isGood(fix),
      ranked.count == 1 || ranked[1].distance - first.distance >= clearLead
    {
      found.suggested = first.store
    }
    return found
  }
}
