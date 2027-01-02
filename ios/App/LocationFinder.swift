import CaptureKit
import CoreLocation

/// Asks the phone where it is, once for each scan, if the person has allowed it. It listens
/// only while the scanner is open and stops at the first good answer.
@MainActor
final class LocationFinder: NSObject, @MainActor CLLocationManagerDelegate {
  private let manager = CLLocationManager()
  private var fix: Fix?
  private var isLooking = false
  /// Only `ask` may bring up iOS's question, so it never lands on top of the camera's.
  private var isAsking = false

  var grant: Grant {
    switch manager.authorizationStatus {
    case .notDetermined: .notAsked
    case .authorizedWhenInUse, .authorizedAlways: .on
    default: .off
    }
  }

  override init() {
    super.init()
    manager.desiredAccuracy = kCLLocationAccuracyBest
    manager.delegate = self
  }

  /// Called as the scanner opens, so that the answer is usually there when the scan is.
  func start() {
    fix = nil
    isLooking = true
    listen()
  }

  /// Asks for permission and, if it is given, where the phone is now.
  func ask() async -> Fix? {
    isAsking = true
    defer { isAsking = false }
    start()
    // Time spent on iOS's question doesn't count.
    var tries = 50
    while isLooking, tries > 0 {
      try? await Task.sleep(for: .milliseconds(100))
      if grant == .on { tries -= 1 }
    }
    return finish()
  }

  /// The scanner has closed: stops listening, gives the best fix so far and forgets it.
  func finish() -> Fix? {
    stop()
    defer { fix = nil }
    return fix
  }

  private func stop() {
    isLooking = false
    manager.stopUpdatingLocation()
  }

  private func listen() {
    switch manager.authorizationStatus {
    case .notDetermined: if isAsking { manager.requestWhenInUseAuthorization() } else { stop() }
    case .authorizedWhenInUse, .authorizedAlways: manager.startUpdatingLocation()
    default: stop()
    }
  }

  func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
    if isLooking { listen() }
  }

  func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
    guard isLooking, let place = locations.last, place.horizontalAccuracy >= 0 else { return }
    let new = Fix(
      latitude: place.coordinate.latitude, longitude: place.coordinate.longitude,
      accuracy: place.horizontalAccuracy, takenAt: place.timestamp)
    // The first answer may be one remembered from the last place.
    let isRecent = Date.now.timeIntervalSince(new.takenAt) < 15
    if isRecent || fix == nil { fix = new }
    if isRecent, StoreFinder.isGood(new) { stop() }
  }

  func locationManager(_ manager: CLLocationManager, didFailWithError error: any Error) {
    // "Unknown for now" is followed by another try; anything else is final.
    if (error as? CLError)?.code != .locationUnknown { stop() }
  }
}
