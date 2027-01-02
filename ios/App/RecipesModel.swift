import CaptureKit
import Foundation
import Observation

/// The recipes this phone carries, read away from the screen.
@MainActor @Observable
final class RecipesModel {
  /// Nil until the server has given some, and after they are taken away.
  private(set) var book: RecipeBook?
  private(set) var checkedAt: Date?
  /// False until the phone's own storage has been looked at.
  private(set) var isLoaded = false
  /// There is a copy, but it couldn't be read.
  private(set) var isUnreadable = false

  private var copy: KitchenCopy?
  /// The latest reading wins, should two overlap.
  private var readings = 0

  func open(_ copy: KitchenCopy) {
    self.copy = copy
    Task { await load() }
  }

  func load() async {
    guard let copy else { return }
    readings += 1
    let reading = readings
    let found = await Task.detached { Result { (try copy.read(), copy.checkedAt) } }.value
    guard reading == readings else { return }
    isLoaded = true
    switch found {
    case .success(let (new, moment)):
      if new != book { book = new }
      checkedAt = moment
      isUnreadable = false
    // What was read before still stands.
    case .failure: isUnreadable = book == nil
    }
  }
}
