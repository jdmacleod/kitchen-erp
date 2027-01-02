import Foundation
import Testing

@testable import CaptureKit

/// A store so many metres north of the synthetic origin, in the open Atlantic.
private func item(_ name: String, north metres: Double, location: String = "Main") -> String {
  """
  {"id":"\(UUID().uuidString.lowercased())","vendor_name":"\(name)","location_name":"\(location)",
   "lat":"\(metres / 110_574)","lon":"-30.000000","parent_location_id":null}
  """
}

private func list(_ items: String...) -> Data {
  Data("{\"items\":[\(items.joined(separator: ","))]}".utf8)
}

private let now = Date(timeIntervalSince1970: 1_798_000_000)

private func fix(accuracy: Double = 10, age: TimeInterval = 5) -> Fix {
  Fix(latitude: 0, longitude: -30, accuracy: accuracy, takenAt: now.addingTimeInterval(-age))
}

@Suite final class StoreFinderTests {
  private let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
  private var kept: StoreList { StoreList(root: root) }

  deinit { try? FileManager.default.removeItem(at: root) }

  /// 6B.3, each rule at its edge.
  @Test(arguments: [
    ("one in range", [140.0], 10.0, true),
    ("just out of range", [155.0], 10.0, false),
    ("none near", [5000.0], 10.0, false),
    ("a clear lead", [20.0, 100.0], 10.0, true),
    ("two close together", [20.0, 90.0], 10.0, false),
    ("stalls at one market", [20.0, 20.0, 20.0], 10.0, false),
    ("a fix just good enough", [20.0], 65.0, true),
    ("a poor fix", [20.0], 66.0, false),
  ])
  func aStoreIsSuggestedOnlyWhenItIsClear(
    what: String, distances: [Double], accuracy: Double, isSuggested: Bool
  ) throws {
    let items = distances.enumerated().map { item("Store \($0.offset)", north: $0.element) }
    let stores = try kept.replace(with: Data("{\"items\":[\(items.joined(separator: ","))]}".utf8))
    let found = StoreFinder.look(around: fix(accuracy: accuracy), at: now, in: stores)
    #expect((found.suggested?.vendorName == "Store 0") == isSuggested, "\(what)")
    #expect((found.suggested == nil) == !isSuggested, "\(what)")
    // Whatever is decided, there is something to choose from.
    #expect(found.nearest.count == distances.count, "\(what)")
  }

  @Test func theNearestFewAreOfferedInOrder() throws {
    let far = (1...8).reversed().map { item("Store \($0)", north: Double($0) * 300) }
    let stores = try kept.replace(with: Data("{\"items\":[\(far.joined(separator: ","))]}".utf8))
    let nearest = StoreFinder.look(around: fix(), at: now, in: stores).nearest
    #expect(nearest.map(\.store.vendorName) == (1...5).map { "Store \($0)" })
    #expect(abs(nearest[0].distance - 300) < 3)
  }

  @Test func anOldOrMissingFixSaysNothing() throws {
    let stores = try kept.replace(with: list(item("Larkspur Market", north: 10)))
    #expect(StoreFinder.look(around: fix(age: 121), at: now, in: stores) == Nearby())
    #expect(StoreFinder.look(around: fix(accuracy: -1), at: now, in: stores) == Nearby())
    #expect(StoreFinder.look(around: fix(), at: now, in: []) == Nearby())
  }

  @Test func aPlaceIsKnownByItsIdAndATypedOneByItsLabel() throws {
    let stores = try kept.replace(
      with: list(item("Larkspur Market", north: 10), item("Larkspur Market", north: 900)))
    let (here, there) = (stores[0].choice(.nearby), stores[1].choice(.person))
    #expect(here.isSamePlace(as: stores[0].choice(.person)) && !here.isSamePlace(as: there))
    let typed = StoreChoice(id: nil, name: "larkspur market", source: .person)
    #expect(typed.isSamePlace(as: StoreChoice(id: nil, name: "Larkspur Market", source: .person)))
    #expect(!typed.isSamePlace(as: here))
  }

  @Test func theListIsKeptAcrossLaunches() throws {
    #expect(try kept.read().isEmpty)
    let stores = try kept.replace(
      with: list(item("Larkspur Market", north: 10, location: "Hill Road")))
    #expect(try kept.read() == stores)
    let choice = stores[0].choice(.nearby)
    #expect(choice.id == stores[0].id && choice.source == .nearby)
    #expect(choice.name == "Larkspur Market" && choice.location == "Hill Road")
  }

  @Test(arguments: [
    "not json", "{}", #"{"items":[{"id":"x"}]}"#,
    #"{"items":[{"id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","vendor_name":"A","location_name":"B","lat":"91","lon":"0"}]}"#,
  ])
  func aBadListIsRefusedAndTheLastOneStays(body: String) throws {
    let stores = try kept.replace(with: list(item("Larkspur Market", north: 10)))
    #expect(throws: (any Error).self) { try kept.replace(with: Data(body.utf8)) }
    #expect(try kept.read() == stores)
  }
}
