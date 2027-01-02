import CaptureKit
import CoreLocation

/// Asks the phone where it is, once for each scan. It listens only while the scanner is
/// open and stops at the first good answer. A refusal is only a missing suggestion.
@MainActor
final class LocationFinder: NSObject, @MainActor CLLocationManagerDelegate {
  private let manager = CLLocationManager()
  private var fix: Fix?
  private var isLooking = false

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

  func stop() {
    isLooking = false
    manager.stopUpdatingLocation()
  }

  /// The best fix so far, waiting a moment if a good one is still on its way.
  func result(within seconds: Double = 2) async -> Fix? {
    let deadline = Date.now.addingTimeInterval(seconds)
    while isLooking, Date.now < deadline {
      try? await Task.sleep(for: .milliseconds(100))
    }
    stop()
    return fix
  }

  private func listen() {
    switch manager.authorizationStatus {
    case .notDetermined: manager.requestWhenInUseAuthorization()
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
