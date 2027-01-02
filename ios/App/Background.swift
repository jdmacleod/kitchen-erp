import BackgroundTasks
import UIKit
import UserNotifications

/// Asks iOS for a little more time, so that what is being sent can finish after the app is
/// left. Usually about 30 seconds.
@MainActor
final class ExtraTime {
  private var id = UIBackgroundTaskIdentifier.invalid

  /// `onExpiry` must stop the work at once: iOS ends an app that carries on.
  init(onExpiry: @escaping @MainActor @Sendable () -> Void) {
    id = UIApplication.shared.beginBackgroundTask(withName: "Sending receipts") { [weak self] in
      onExpiry()
      self?.end()
    }
  }

  func end() {
    guard id != .invalid else { return }
    UIApplication.shared.endBackgroundTask(id)
    id = .invalid
  }
}

/// A visit from iOS while the app is closed. Whether and when one comes is up to iOS.
enum BackgroundRefresh {
  /// Also named in Info.plist, which iOS checks it against.
  static let identifier = (Bundle.main.bundleIdentifier ?? "") + ".sync"

  /// Asks for one visit, or withdraws the request when there is nothing to send.
  static func request(_ isNeeded: Bool) {
    guard isNeeded else {
      BGTaskScheduler.shared.cancel(taskRequestWithIdentifier: identifier)
      return
    }
    let request = BGAppRefreshTaskRequest(identifier: identifier)
    request.earliestBeginDate = .now.addingTimeInterval(30 * 60)
    // Refused when background refresh is off: receipts then go when the app is next opened.
    try? BGTaskScheduler.shared.submit(request)
  }
}

/// The number on the app's icon: receipts that are only on this phone. iOS counts a badge
/// as a notification, so the person is asked first, from Settings.
enum Badge {
  enum Permission {
    case notAsked
    case on
    case off
  }

  static func permission() async -> Permission {
    let settings = await UNUserNotificationCenter.current().notificationSettings()
    if settings.authorizationStatus == .notDetermined { return .notAsked }
    return settings.badgeSetting == .enabled ? .on : .off
  }

  static func ask() async {
    _ = try? await UNUserNotificationCenter.current().requestAuthorization(options: .badge)
  }

  /// Does nothing until it is allowed.
  static func show(_ count: Int) async {
    try? await UNUserNotificationCenter.current().setBadgeCount(count)
  }
}
