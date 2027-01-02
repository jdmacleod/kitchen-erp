import CryptoKit
import Foundation

/// Why a receipt could not be kept. Nothing of it is left behind.
public enum SaveError: Error, Equatable, Sendable {
  case noPages
  case diskFull
  /// Too many pages to stay readable as one image.
  case tooLong
  case failed
}

/// What is on the phone: the receipts, and any whose files no longer match their record.
public struct Shelf: Equatable, Sendable {
  public var receipts: [Receipt]
  /// Folders that hold something but not a whole receipt. Shown, never hidden or deleted.
  public var damaged: [UUID]

  public init(receipts: [Receipt] = [], damaged: [UUID] = []) {
    self.receipts = receipts
    self.damaged = damaged
  }
}

extension Shelf {
  /// How many are only on this phone.
  public var unsentCount: Int { receipts.count { $0.state != .onServer } }

  /// The stores receipts were lately filed under, newest first, each once.
  public var recentStores: [StoreChoice] {
    receipts.compactMap(\.store).reduce(into: []) { found, store in
      if !found.contains(where: store.isSamePlace) { found.append(store) }
    }
  }
}

/// What an interrupted save came to, found when the app next opens.
public struct Recovery: Equatable, Sendable {
  /// Everything had been written, so the receipt was put on the shelf.
  public var recovered: [UUID]
  /// Too little was written to make a receipt. The person is told, then these go.
  public var incomplete: [UUID]
  /// Complete or possibly so, but not on the shelf yet, as when the disk is full. Kept, and
  /// tried again when the app next opens.
  public var waiting: [UUID]

  public init(recovered: [UUID] = [], incomplete: [UUID] = [], waiting: [UUID] = []) {
    self.recovered = recovered
    self.incomplete = incomplete
    self.waiting = waiting
  }
}

/// Keeps scanned receipts in the app's own storage.
///
///     receipts/<id>/receipt.json   the record
///                   image.jpg      the joined image, written once
///                   pages/1.jpg    each page, kept until the server has the receipt
///     incoming/<id>/…              a save under way
///     new-stores.json              stores the server doesn't have yet
///
/// A save is written whole under `incoming` and then moved onto the shelf in one step,
/// which either happens or doesn't. So a receipt is never listed without its image, and a
/// save cut short is found and reported instead of vanishing (criterion 6B.7).
public actor ReceiptStore {
  private let shelf: URL
  private let incoming: URL
  let files: any FileWriting
  let newStoresFile: URL
  private let join: @Sendable ([Data]) throws -> Data
  /// Images whose bytes were found to match their record since the app opened.
  private var verified: Set<UUID> = []

  /// `root` is the app's own folder. Both parts of it stay out of device backups (R5).
  public init(root: URL) throws {
    try self.init(root: root, files: DiskFiles(), join: { try PageJoiner.join($0) })
  }

  init(
    root: URL, files: any FileWriting, join: @escaping @Sendable ([Data]) throws -> Data
  ) throws {
    shelf = root.appending(path: "receipts", directoryHint: .isDirectory)
    incoming = root.appending(path: "incoming", directoryHint: .isDirectory)
    newStoresFile = root.appending(path: "new-stores.json")
    self.files = files
    self.join = join
    for var folder in [shelf, incoming] {
      try FileManager.default.createDirectory(
        at: folder, withIntermediateDirectories: true, attributes: Self.protection)
      var values = URLResourceValues()
      values.isExcludedFromBackup = true
      try folder.setResourceValues(values)
    }
  }

  // MARK: Saving

  /// Keeps one scan from its pages, in the order they were scanned.
  public func save(
    pages: [Data], scannedAt: Date, timeZone: TimeZone, store: StoreChoice?
  ) async throws(SaveError) -> Receipt {
    try await save(
      pageCount: pages.count, scannedAt: scannedAt, timeZone: timeZone, store: store
    ) { pages[$0] }
  }

  /// Keeps one scan, asking for each page in turn. The scan's folder is made before the first
  /// is asked for, and each is written as it comes, so a scan cut short at any point is found
  /// when the app next opens.
  public func save(
    pageCount: Int, scannedAt: Date, timeZone: TimeZone, store: StoreChoice?,
    page: @Sendable (Int) async throws -> Data
  ) async throws(SaveError) -> Receipt {
    guard pageCount > 0 else { throw .noPages }
    let id = UUID()
    let folder = incoming.folder(id)
    do {
      try FileManager.default.createDirectory(
        at: folder.pages, withIntermediateDirectories: true, attributes: Self.protection)
      var pages: [Data] = []
      for index in 0..<pageCount {
        let data = try await page(index)
        try files.write(data, to: folder.page(index + 1))
        pages.append(data)
      }
      let image = try join(pages)
      try files.write(image, to: folder.image)
      let day = ReceiptName.day(of: scannedAt, in: timeZone)
      let receipt = Receipt(
        id: id, scannedAt: scannedAt, day: day,
        name: ReceiptName.make(day: day, storeName: store?.name, taken: try takenNames()),
        store: store, pageCount: pages.count, sha256: Self.digest(image), byteCount: image.count)
      // Last, so that a folder with a record had everything else first.
      try files.write(Self.encoder.encode(receipt), to: folder.record)
      try files.move(folder, to: shelf.folder(id))
      return receipt
    } catch {
      try? FileManager.default.removeItem(at: folder)
      if error as? JoinError == .tooLong { throw .tooLong }
      throw Self.isDiskFull(error) ? .diskFull : .failed
    }
  }

  /// Settles saves that were cut short. Call once, before the first `contents()`. Throws
  /// when files can't be read for now, as on a locked phone, so that nothing is judged
  /// incomplete, and so offered for deletion, only because it could not be seen.
  public func recover() throws -> Recovery {
    var found = Recovery()
    for id in try folders(in: incoming) {
      let folder = incoming.folder(id)
      do {
        if try Self.isWhole(folder, id: id) {
          try files.move(folder, to: shelf.folder(id))
          found.recovered.append(id)
        } else {
          found.incomplete.append(id)
        }
      } catch CocoaError.fileReadNoPermission {
        throw CocoaError(.fileReadNoPermission)
      } catch {
        found.waiting.append(id)
      }
    }
    return found
  }

  /// Removes what an interrupted save left, once the person has been told of it.
  public func discardIncomplete(_ id: UUID) throws {
    try FileManager.default.removeItem(at: incoming.folder(id))
  }

  // MARK: Reading

  /// Everything kept, newest first. Throws when it can't be read for now, which is not the
  /// same as having no receipts or damaged ones.
  public func contents() throws -> Shelf {
    var found = Shelf()
    for id in try folders(in: shelf) {
      do {
        if let receipt = try intact(id) {
          found.receipts.append(receipt)
        } else {
          found.damaged.append(id)
        }
      } catch CocoaError.fileReadNoPermission {
        throw CocoaError(.fileReadNoPermission)
      } catch {
        found.damaged.append(id)
      }
    }
    found.receipts.sort { ($0.scannedAt, $0.name) > ($1.scannedAt, $1.name) }
    return found
  }

  /// A receipt whose image is the one that was saved. The bytes are read once after the
  /// app opens, and the size is checked every time.
  private func intact(_ id: UUID) throws -> Receipt? {
    let folder = shelf.folder(id)
    guard let receipt = try Self.record(in: folder, id: id),
      Self.size(of: folder.image) == receipt.byteCount
    else { return nil }
    if !verified.contains(id) {
      guard let image = try Self.read(folder.image), Self.digest(image) == receipt.sha256
      else { return nil }
      verified.insert(id)
    }
    return receipt
  }

  /// The saved image, or nil when its bytes are no longer the ones that were saved.
  public func image(of receipt: Receipt) -> Data? {
    guard let data = try? Data(contentsOf: shelf.folder(receipt.id).image),
      Self.digest(data) == receipt.sha256
    else { return nil }
    return data
  }

  // MARK: Changing

  /// Files a receipt under another date or store. The label follows; the image never
  /// changes. Once the server has it the store stays as sent, and is changed there.
  ///
  /// `new` is a store made for it, written first so that the receipt never names one that
  /// was lost.
  public func refile(
    _ id: UUID, day: String, store: StoreChoice?, new: NewStore? = nil
  ) throws -> Receipt {
    if let new { try keep(newStores().filter { $0.id != new.id } + [new]) }
    return try change(id) { receipt in
      receipt.day = day
      if receipt.document == nil { receipt.store = store }
      receipt.name = ReceiptName.make(
        day: day, storeName: receipt.store?.name, taken: try takenNames(except: id))
    }
  }

  /// The store a new one became, for a receipt here or on the server.
  func relabel(_ id: UUID, as store: StoreChoice?) throws {
    try change(id) { receipt in
      receipt.store = store
      receipt.name = ReceiptName.make(
        day: receipt.day, storeName: store?.name, taken: try takenNames(except: id))
    }
  }

  /// The server has it. Its separate pages are no longer needed; the joined image stays.
  public func markSent(
    _ id: UUID, document: UUID, storeDropped: Bool = false, at moment: Date
  ) throws {
    try change(id) {
      $0.document = document
      $0.sentAt = moment
      $0.storeDropped = storeDropped ? true : nil
      $0.refusal = nil
    }
    try? FileManager.default.removeItem(at: shelf.folder(id).pages)
  }

  /// The server won't take it, or with nil, it is to be tried again.
  public func markRefused(_ id: UUID, _ reason: RefusalReason?) throws {
    try change(id) { $0.refusal = reason }
  }

  @discardableResult
  private func change(_ id: UUID, _ edit: (inout Receipt) throws -> Void) throws -> Receipt {
    let folder = shelf.folder(id)
    guard var receipt = try Self.record(in: folder, id: id) else { throw SaveError.failed }
    try edit(&receipt)
    do {
      try files.write(Self.encoder.encode(receipt), to: folder.record)
    } catch {
      throw Self.isDiskFull(error) ? SaveError.diskFull : SaveError.failed
    }
    return receipt
  }

  /// Deletes a receipt and its pages from this phone. The caller has asked first.
  public func delete(_ id: UUID) throws {
    try FileManager.default.removeItem(at: shelf.folder(id))
  }

  /// Removes receipts the server took before `moment` (R4). One that is only on this phone
  /// is never touched, however old (6C.8), nor is one that no longer matches its record.
  public func clearSent(before moment: Date, except held: UUID? = nil) throws {
    for receipt in try contents().receipts where receipt.id != held {
      guard receipt.state == .onServer, let sentAt = receipt.sentAt, sentAt < moment
      else { continue }
      try delete(receipt.id)
    }
  }

  // MARK: Files

  /// Readable only while the phone is unlocked.
  private static var protection: [FileAttributeKey: Any] {
    #if os(iOS)
      [.protectionKey: FileProtectionType.complete]
    #else
      [:]
    #endif
  }

  private static let encoder: JSONEncoder = {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.sortedKeys]
    return encoder
  }()

  /// Labels in use, a damaged receipt's among them.
  private func takenNames(except id: UUID? = nil) throws -> Set<String> {
    let others = try folders(in: shelf).filter { $0 != id }
    return Set(try others.compactMap { try Self.record(in: shelf.folder($0), id: $0)?.name })
  }

  private func folders(in parent: URL) throws -> [UUID] {
    try FileManager.default.contentsOfDirectory(atPath: parent.path)
      .compactMap(UUID.init(uuidString:)).sorted { $0.uuidString < $1.uuidString }
  }

  /// Nil when there is no such file. Any other trouble is thrown, since the file may be fine.
  private static func read(_ file: URL) throws -> Data? {
    do {
      return try Data(contentsOf: file, options: .mappedIfSafe)
    } catch CocoaError.fileReadNoSuchFile {
      return nil
    }
  }

  private static func record(in folder: URL, id: UUID) throws -> Receipt? {
    guard let data = try read(folder.record),
      let receipt = try? JSONDecoder().decode(Receipt.self, from: data), receipt.id == id
    else { return nil }
    return receipt
  }

  /// Has its record, its image byte for byte, and every page.
  private static func isWhole(_ folder: URL, id: UUID) throws -> Bool {
    guard let receipt = try record(in: folder, id: id),
      let image = try read(folder.image), digest(image) == receipt.sha256
    else { return false }
    return (1...max(receipt.pageCount, 1)).allSatisfy { size(of: folder.page($0)) ?? 0 > 0 }
  }

  private static func size(of file: URL) -> Int? {
    try? file.resourceValues(forKeys: [.fileSizeKey]).fileSize
  }

  private static func digest(_ data: Data) -> String {
    SHA256.hash(data: data).hex
  }

  private static func isDiskFull(_ error: any Error) -> Bool {
    var next: NSError? = error as NSError
    while let error = next {
      if error.domain == NSCocoaErrorDomain, error.code == NSFileWriteOutOfSpaceError {
        return true
      }
      if error.domain == NSPOSIXErrorDomain, error.code == Int(ENOSPC) { return true }
      next = error.userInfo[NSUnderlyingErrorKey] as? NSError
    }
    return false
  }
}

extension URL {
  fileprivate func folder(_ id: UUID) -> URL {
    appending(path: id.uuidString, directoryHint: .isDirectory)
  }
  fileprivate var record: URL { appending(path: "receipt.json") }
  fileprivate var image: URL { appending(path: "image.jpg") }
  fileprivate var pages: URL { appending(path: "pages", directoryHint: .isDirectory) }
  fileprivate func page(_ number: Int) -> URL { pages.appending(path: "\(number).jpg") }
}
