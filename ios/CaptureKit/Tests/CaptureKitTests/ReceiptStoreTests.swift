import Foundation
import Testing

@testable import CaptureKit

/// Writes until told to stop, then fails as a full disk would.
private final class FailingFiles: FileWriting, @unchecked Sendable {
  private let allowed: Int
  private let error: any Error
  private var steps = 0  // used from one actor only

  init(allowed: Int, error: any Error) {
    self.allowed = allowed
    self.error = error
  }

  private func step() throws {
    steps += 1
    if steps > allowed { throw error }
  }

  func write(_ data: Data, to file: URL) throws {
    try step()
    try DiskFiles().write(data, to: file)
  }

  func move(_ folder: URL, to place: URL) throws {
    try step()
    try DiskFiles().move(folder, to: place)
  }
}

private let image = Data("the joined image".utf8)
private let pages = [Data("page one".utf8), Data("page two".utf8)]
private let market = StoreChoice(id: UUID(), name: "Larkspur Market", source: .person)
/// Two pages, the image, the record and the move.
private let stepsInASave = 5

@Suite final class ReceiptStoreTests {
  private let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
  private let scanned = Date(timeIntervalSince1970: 1_798_000_000)

  deinit { try? FileManager.default.removeItem(at: root) }

  /// A store that joins pages without needing real pictures.
  private func open(
    files: any FileWriting = DiskFiles(),
    join: @escaping @Sendable ([Data]) throws -> Data = { _ in image }
  ) throws -> ReceiptStore {
    try ReceiptStore(root: root, files: files, join: join)
  }

  private func save(_ store: ReceiptStore, at moment: Date? = nil) async throws -> Receipt {
    try await store.save(
      pages: pages, scannedAt: moment ?? scanned, timeZone: .gmt, store: market)
  }

  private func leftovers(_ folder: String) throws -> [String] {
    try FileManager.default.contentsOfDirectory(atPath: root.appending(path: folder).path)
  }

  private func path(_ receipt: Receipt, _ file: String, in folder: String = "receipts") -> URL {
    root.appending(path: "\(folder)/\(receipt.id.uuidString)/\(file)")
  }

  /// 6B.5
  @Test func aSavedReceiptIsTheSameAfterARelaunch() async throws {
    let saved = try await save(open())
    let again = try open()
    #expect(try await again.recover() == Recovery())
    #expect(try await again.contents() == Shelf(receipts: [saved]))
    #expect(await again.image(of: saved) == image)
    #expect(saved.byteCount == image.count && saved.pageCount == 2)
    #expect(try Data(contentsOf: path(saved, "pages/2.jpg")) == pages[1])
  }

  /// 6B.7: whichever step the disk fills at, nothing is listed and nothing is left.
  @Test(arguments: 0..<stepsInASave)
  func aFullDiskLeavesNothing(allowed: Int) async throws {
    let full = CocoaError(.fileWriteOutOfSpace)
    let store = try open(files: FailingFiles(allowed: allowed, error: full))
    await #expect(throws: SaveError.diskFull) { try await self.save(store) }
    #expect(try await store.contents() == Shelf())
    #expect(try leftovers("receipts").isEmpty && leftovers("incoming").isEmpty)
  }

  @Test func aFullDiskIsKnownByItsPosixErrorToo() async throws {
    let inner = NSError(domain: NSPOSIXErrorDomain, code: Int(ENOSPC))
    let outer = CocoaError(.fileWriteUnknown, userInfo: [NSUnderlyingErrorKey: inner])
    let store = try open(files: FailingFiles(allowed: 2, error: outer))
    await #expect(throws: SaveError.diskFull) { try await self.save(store) }
    let other = try open(
      files: FailingFiles(allowed: 2, error: CocoaError(.fileWriteNoPermission)))
    await #expect(throws: SaveError.failed) { try await self.save(other) }
  }

  /// 6B.7: the app was killed after the last write and before the move.
  @Test func aWholeSaveThatWasCutShortIsRecovered() async throws {
    let store = try open()
    let saved = try await save(store)
    try interrupt(saved)
    let again = try open()
    #expect(try await again.contents() == Shelf())
    #expect(try await again.recover() == Recovery(recovered: [saved.id]))
    #expect(try await again.contents() == Shelf(receipts: [saved]))
  }

  /// 6B.7: killed earlier. It is reported, not listed, and stays until the person knows.
  @Test(arguments: ["receipt.json", "image.jpg", "pages/2.jpg"])
  func aPartialSaveIsReported(missing: String) async throws {
    let store = try open()
    let saved = try await save(store)
    try interrupt(saved)
    try FileManager.default.removeItem(at: path(saved, missing, in: "incoming"))
    for _ in 1...2 {
      #expect(try await store.recover() == Recovery(incomplete: [saved.id]))
      #expect(try await store.contents() == Shelf())
    }
    try await store.discardIncomplete(saved.id)
    #expect(try await store.recover() == Recovery())
  }

  /// 6B.7: the pages are on the disk before the slow part begins.
  @Test func aScanCutShortWhileJoiningIsReported() async throws {
    let incoming = root.appending(path: "incoming")
    let store = try open(join: { _ in
      let id = try #require(FileManager.default.contentsOfDirectory(atPath: incoming.path).first)
      let kept = incoming.appending(path: "\(id)/pages/2.jpg")
      #expect(try Data(contentsOf: kept) == pages[1])
      return image
    })
    _ = try await save(store)
  }

  /// 6B.7: even before the first page is ready, there is something to find.
  @Test func aScanCutShortBeforeItsFirstPageIsReported() async throws {
    let store = try open()
    await #expect(throws: SaveError.failed) {
      try await store.save(pageCount: 2, scannedAt: self.scanned, timeZone: .gmt, store: nil) { _ in
        #expect(try await store.recover().incomplete.count == 1)
        throw CocoaError(.fileWriteUnknown)
      }
    }
    #expect(try await store.recover() == Recovery())
  }

  @Test func aReceiptTooLongToReadIsSaidToBe() async throws {
    let store = try open(join: { _ in throw JoinError.tooLong })
    await #expect(throws: SaveError.tooLong) { try await self.save(store) }
    #expect(try leftovers("incoming").isEmpty)
  }

  @Test func recentStoresAreListedOnceNewestFirst() async throws {
    let store = try open()
    for (minutes, name) in ["Larkspur Market", "Gullwing Grocer", "larkspur market"].enumerated() {
      _ = try await store.save(
        pages: pages, scannedAt: scanned.addingTimeInterval(Double(minutes) * 60), timeZone: .gmt,
        store: StoreChoice(id: nil, name: name, source: .person))
    }
    #expect(
      try await store.contents().recentStores.map(\.name) == ["larkspur market", "Gullwing Grocer"])
  }

  /// A whole scan that can't be moved for now is kept, and never offered for deletion.
  @Test func aWholeSaveThatCannotMoveWaits() async throws {
    let saved = try await save(open())
    try interrupt(saved)
    let full = try open(
      files: FailingFiles(allowed: 0, error: CocoaError(.fileWriteOutOfSpace)))
    #expect(try await full.recover() == Recovery(waiting: [saved.id]))
    #expect(try await open().recover() == Recovery(recovered: [saved.id]))
  }

  /// A locked phone refuses to read the files. That says nothing about what is in them.
  @Test(arguments: ["receipt.json", "image.jpg"])
  func filesThatCannotBeReadAreNotJudged(file: String) async throws {
    let store = try open()
    let saved = try await save(store)
    try setMode(0o000, path(saved, file))
    await #expect(throws: CocoaError.self) { try await self.open().contents() }
    try interrupt(saved)
    await #expect(throws: CocoaError.self) { try await store.recover() }
    try setMode(0o600, path(saved, file, in: "incoming"))
    #expect(try await store.recover() == Recovery(recovered: [saved.id]))
  }

  private func setMode(_ mode: Int, _ file: URL) throws {
    try FileManager.default.setAttributes([.posixPermissions: mode], ofItemAtPath: file.path)
  }

  private func interrupt(_ receipt: Receipt) throws {
    try FileManager.default.moveItem(
      at: path(receipt, ""), to: root.appending(path: "incoming/\(receipt.id.uuidString)"))
  }

  @Test func aReceiptWithoutItsImageIsDamagedNotListed() async throws {
    let store = try open()
    let saved = try await save(store)
    try FileManager.default.removeItem(at: path(saved, "image.jpg"))
    #expect(try await store.contents() == Shelf(damaged: [saved.id]))
  }

  /// A folder that can't be read is an error, never "no receipts".
  @Test func anUnreadableShelfIsNotAnEmptyOne() async throws {
    let store = try open()
    try FileManager.default.removeItem(at: root.appending(path: "receipts"))
    await #expect(throws: (any Error).self) { try await store.contents() }
    await #expect(throws: SaveError.failed) { try await self.save(store) }
  }

  @Test func changedBytesAreNeverHandedOver() async throws {
    let store = try open()
    let saved = try await save(store)
    try Data("the joined imagE".utf8).write(to: path(saved, "image.jpg"))
    #expect(await store.image(of: saved) == nil)
    // The same length, so only the bytes can tell.
    #expect(try await open().contents() == Shelf(damaged: [saved.id]))
  }

  @Test func refilingChangesTheLabelAndNotTheImage() async throws {
    let store = try open()
    let first = try await save(store)
    let second = try await save(store, at: scanned.addingTimeInterval(60))
    #expect(second.name == "\(first.name)-2")
    let grocer = StoreChoice(id: nil, name: "Gullwing Grocer", source: .person)
    let moved = try await store.refile(second.id, day: "2026-11-02", store: grocer)
    #expect(moved.name == "2026-11-02-gullwing-grocer")
    #expect(moved.sha256 == second.sha256 && moved.scannedAt == second.scannedAt)
    // Filing it where it already is does not number it against itself.
    #expect(try await store.refile(moved.id, day: moved.day, store: grocer).name == moved.name)
    #expect(try await store.contents() == Shelf(receipts: [moved, first]))
  }

  @Test func deletingRemovesEveryFile() async throws {
    let store = try open()
    try await store.delete(save(store).id)
    #expect(try await store.contents() == Shelf())
    #expect(try leftovers("receipts").isEmpty)
  }

  /// R5: never in a device backup.
  @Test func scansStayOutOfBackups() throws {
    _ = try open()
    for folder in ["receipts", "incoming"] {
      let values = try root.appending(path: folder).resourceValues(forKeys: [
        .isExcludedFromBackupKey
      ])
      #expect(values.isExcludedFromBackup == true)
    }
  }

  @Test func anEmptyScanIsRefused() async throws {
    let store = try open()
    await #expect(throws: SaveError.noPages) {
      try await store.save(pages: [], scannedAt: .now, timeZone: .gmt, store: nil)
    }
  }
}
