import CryptoKit
import Foundation

/// Why a receipt could not be kept. Nothing of it is left behind.
public enum SaveError: Error, Equatable, Sendable {
  case noPages
  case diskFull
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

/// What an interrupted save came to, found when the app next opens.
public struct Recovery: Equatable, Sendable {
  /// Everything had been written, so the receipt was put on the shelf.
  public var recovered: [UUID]
  /// Too little was written to make a receipt. The person is told, then these go.
  public var incomplete: [UUID]

  public init(recovered: [UUID] = [], incomplete: [UUID] = []) {
    self.recovered = recovered
    self.incomplete = incomplete
  }
}

/// Keeps scanned receipts in the app's own storage.
///
///     receipts/<id>/receipt.json   the record
///                   image.jpg      the joined image, written once
///                   pages/1.jpg    each page, kept until the server has the receipt
///     incoming/<id>/…              a save under way
///
/// A save is written whole under `incoming` and then moved onto the shelf in one step,
/// which either happens or doesn't. So a receipt is never listed without its image, and a
/// save cut short is found and reported instead of vanishing (criterion 6B.7).
public actor ReceiptStore {
  private let shelf: URL
  private let incoming: URL
  private let files: any FileWriting

  /// `root` is the app's own folder. Both parts of it stay out of device backups (R5).
  public init(root: URL) throws {
    try self.init(root: root, files: DiskFiles())
  }

  init(root: URL, files: any FileWriting) throws {
    shelf = root.appending(path: "receipts", directoryHint: .isDirectory)
    incoming = root.appending(path: "incoming", directoryHint: .isDirectory)
    self.files = files
    for var folder in [shelf, incoming] {
      try FileManager.default.createDirectory(
        at: folder, withIntermediateDirectories: true, attributes: Self.protection)
      var values = URLResourceValues()
      values.isExcludedFromBackup = true
      try folder.setResourceValues(values)
    }
  }

  // MARK: Saving

  /// Keeps one scan. `image` is the joined JPEG and `pages` the separate ones, in order.
  public func save(
    image: Data, pages: [Data], scannedAt: Date, timeZone: TimeZone, store: StoreChoice?
  ) throws(SaveError) -> Receipt {
    guard !pages.isEmpty, !image.isEmpty else { throw .noPages }
    let day = ReceiptName.day(of: scannedAt, in: timeZone)
    guard let taken = try? takenNames() else { throw .failed }
    let receipt = Receipt(
      id: UUID(), scannedAt: scannedAt, day: day,
      name: ReceiptName.make(day: day, storeName: store?.name, taken: taken),
      store: store, pageCount: pages.count, sha256: Self.digest(image), byteCount: image.count)
    let folder = incoming.folder(receipt.id)
    do {
      try FileManager.default.createDirectory(
        at: folder.pages, withIntermediateDirectories: true, attributes: Self.protection)
      for (index, page) in pages.enumerated() {
        try files.write(page, to: folder.page(index + 1))
      }
      try files.write(image, to: folder.image)
      // Last, so that a folder with a record had everything else first.
      try files.write(Self.encoder.encode(receipt), to: folder.record)
      try files.move(folder, to: shelf.folder(receipt.id))
    } catch {
      try? FileManager.default.removeItem(at: folder)
      throw Self.isDiskFull(error) ? .diskFull : .failed
    }
    return receipt
  }

  /// Settles saves that were cut short. Call once, before the first `contents()`.
  public func recover() throws -> Recovery {
    var found = Recovery()
    for id in try folders(in: incoming) {
      let folder = incoming.folder(id)
      if Self.whole(folder, id: id) != nil, (try? files.move(folder, to: shelf.folder(id))) != nil {
        found.recovered.append(id)
      } else {
        found.incomplete.append(id)
      }
    }
    return found
  }

  /// Removes what an interrupted save left, once the person has been told of it.
  public func discardIncomplete(_ id: UUID) throws {
    try FileManager.default.removeItem(at: incoming.folder(id))
  }

  // MARK: Reading

  /// Everything kept, newest first. Throws when the folder can't be read, which is not
  /// the same as having no receipts.
  public func contents() throws -> Shelf {
    var found = Shelf()
    for id in try folders(in: shelf) {
      let folder = shelf.folder(id)
      if let receipt = Self.record(in: folder, id: id),
        Self.size(of: folder.image) == receipt.byteCount
      {
        found.receipts.append(receipt)
      } else {
        found.damaged.append(id)
      }
    }
    found.receipts.sort { ($0.scannedAt, $0.name) > ($1.scannedAt, $1.name) }
    return found
  }

  /// The saved image, or nil when its bytes are no longer the ones that were saved.
  public func image(of receipt: Receipt) -> Data? {
    guard let data = try? Data(contentsOf: shelf.folder(receipt.id).image),
      Self.digest(data) == receipt.sha256
    else { return nil }
    return data
  }

  // MARK: Changing

  /// Files a receipt under another date or store. The label follows; the image never changes.
  public func refile(_ id: UUID, day: String, store: StoreChoice?) throws -> Receipt {
    let folder = shelf.folder(id)
    guard var receipt = Self.record(in: folder, id: id) else { throw SaveError.failed }
    receipt.day = day
    receipt.store = store
    receipt.name = ReceiptName.make(
      day: day, storeName: store?.name, taken: try takenNames(except: id))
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

  private func takenNames(except id: UUID? = nil) throws -> Set<String> {
    Set(try contents().receipts.filter { $0.id != id }.map(\.name))
  }

  private func folders(in parent: URL) throws -> [UUID] {
    try FileManager.default.contentsOfDirectory(atPath: parent.path)
      .compactMap(UUID.init(uuidString:)).sorted { $0.uuidString < $1.uuidString }
  }

  private static func record(in folder: URL, id: UUID) -> Receipt? {
    guard let data = try? Data(contentsOf: folder.record),
      let receipt = try? JSONDecoder().decode(Receipt.self, from: data), receipt.id == id
    else { return nil }
    return receipt
  }

  /// A record whose image and every page are there, the image byte for byte.
  private static func whole(_ folder: URL, id: UUID) -> Receipt? {
    guard let receipt = record(in: folder, id: id),
      let image = try? Data(contentsOf: folder.image), digest(image) == receipt.sha256,
      (1...max(receipt.pageCount, 1)).allSatisfy({ size(of: folder.page($0)) ?? 0 > 0 })
    else { return nil }
    return receipt
  }

  private static func size(of file: URL) -> Int? {
    try? file.resourceValues(forKeys: [.fileSizeKey]).fileSize
  }

  private static func digest(_ data: Data) -> String {
    SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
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
