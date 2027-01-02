import Foundation

/// The two steps of a save that can fail, so that tests can make them.
protocol FileWriting: Sendable {
  func write(_ data: Data, to file: URL) throws
  func move(_ folder: URL, to place: URL) throws
}

struct DiskFiles: FileWriting {
  /// Replaces the file whole or not at all, and waits until it is on the disk.
  func write(_ data: Data, to file: URL) throws {
    #if os(iOS)
      try data.write(to: file, options: [.atomic, .completeFileProtection])
    #else
      try data.write(to: file, options: .atomic)
    #endif
    let handle = try FileHandle(forReadingFrom: file)
    defer { try? handle.close() }
    try handle.synchronize()
  }

  func move(_ folder: URL, to place: URL) throws {
    try FileManager.default.moveItem(at: folder, to: place)
  }
}
