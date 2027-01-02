import Foundation

/// Why the server can't be used just now. Nothing is lost by any of these.
public enum ServerTrouble: Error, Equatable, Sendable {
  /// No answer. Normal away from home.
  case unreachable
  /// Something answered that isn't the household's server.
  case stranger
  /// A Kitchen ERP server that doesn't know this phone: its access was removed, or the
  /// server is another household's. `hello` keeps from saying which.
  case unknownPhone
  /// The token was revoked, or may not do this.
  case refusedToken
  /// It answered, but not usefully.
  case unwell
}

/// What the server made of one receipt.
public enum SendOutcome: Equatable, Sendable {
  case accepted(document: UUID, storeDropped: Bool)
  /// It won't ever take this one as it is.
  case refused(RefusalReason)
}

public enum RefusalReason: String, Codable, Equatable, Sendable {
  case tooLarge
  case notAnImage
  case invalid
}

/// The three things the phone asks of the server (docs/spec/19, 6A).
public struct Server: Sendable {
  public typealias Exchange =
    @Sendable (_ request: URLRequest, _ body: Data?) async throws -> (Data, HTTPURLResponse)

  private let connection: Connection
  private let exchange: Exchange

  public init(_ connection: Connection, exchange: @escaping Exchange = Self.overTheNetwork) {
    self.connection = connection
    self.exchange = exchange
  }

  /// Looks for the household's server everywhere it may be, and gives the connection with
  /// the address that proved itself first. Each address gets a head start on the next, so
  /// the usual one is normally the only one asked.
  public static func find(
    _ connection: Connection, headStart: Duration = .seconds(2),
    exchange: @escaping Exchange = Self.overTheNetwork
  ) async throws(ServerTrouble) -> Connection {
    let found = await withTaskGroup(of: Result<Connection, ServerTrouble>.self) { group in
      for (place, address) in connection.addresses.enumerated() {
        group.addTask {
          do throws(ServerTrouble) {
            if place > 0 { try? await Task.sleep(for: headStart * place) }
            guard !Task.isCancelled else { throw .unreachable }
            let candidate = connection.at(address)
            try await Server(candidate, exchange: exchange).prove()
            return .success(candidate)
          } catch { return .failure(error) }
        }
      }
      var trouble = ServerTrouble.unreachable
      for await result in group {
        switch result {
        case .success:
          group.cancelAll()
          return result
        // The server itself having a problem says more than another device at an old address.
        case .failure(.unwell): trouble = .unwell
        case .failure(.unknownPhone): if trouble != .unwell { trouble = .unknownPhone }
        case .failure(let other): if trouble == .unreachable { trouble = other }
        }
      }
      return .failure(trouble)
    }
    return try found.get()
  }

  /// Makes sure this is the server that made the token, before the token is sent.
  public func prove() async throws(ServerTrouble) {
    struct Hello: Encodable {
      let tokenId: String
      let nonce: String
    }
    struct Answer: Decodable { let proof: String }
    var generator = SystemRandomNumberGenerator()
    let nonce = (0..<32).map { _ in UInt8.random(in: 0...255, using: &generator) }.hex
    let hello = Hello(tokenId: connection.tokenID.uuidString.lowercased(), nonce: nonce)
    var request = self.request("capture/hello", method: "POST", isSigned: false)
    request.setValue("application/json", forHTTPHeaderField: "Content-Type")
    let encoder = JSONEncoder()
    encoder.keyEncodingStrategy = .convertToSnakeCase
    guard let body = try? encoder.encode(hello) else { throw .unwell }
    let (data, response) = try await ask(request, body)
    if response.statusCode >= 500 || response.statusCode == 429 { throw .unwell }
    guard response.statusCode == 200,
      let answer = try? JSONDecoder().decode(Answer.self, from: data),
      answer.proof.wholeMatch(of: /[0-9a-f]{64}/) != nil
    else { throw .stranger }
    guard connection.isProof(answer.proof, of: nonce) else { throw .unknownPhone }
  }

  /// The store list as the server wrote it. Call `prove` first.
  public func stores() async throws(ServerTrouble) -> Data {
    let (data, response) = try await ask(request("capture/stores", method: "GET"), nil)
    switch response.statusCode {
    case 200: return data
    case 401, 403: throw .refusedToken
    default: throw .unwell
    }
  }

  /// Sends one receipt. Every try sends the same bytes. Call `prove` first.
  /// `newStore` is the one the receipt names, when it names one.
  public func send(
    _ receipt: Receipt, newStore: NewStore? = nil, image: Data
  ) async throws(ServerTrouble) -> SendOutcome {
    struct Answer: Decodable {
      struct Document: Decodable { let id: UUID }
      let document: Document
      let storeHint: String?
    }
    let form = ReceiptForm(receipt: receipt, newStore: newStore, image: image)
    var request = self.request("receipts", method: "POST")
    request.timeoutInterval = 180
    request.setValue(form.contentType, forHTTPHeaderField: "Content-Type")
    request.setValue(form.retryKey, forHTTPHeaderField: "Idempotency-Key")
    let (data, response) = try await ask(request, form.body)
    switch response.statusCode {
    case 200, 201:
      // Without a document id nothing says it was kept, so it is tried again.
      let decoder = JSONDecoder()
      decoder.keyDecodingStrategy = .convertFromSnakeCase
      guard let answer = try? decoder.decode(Answer.self, from: data) else { throw .unwell }
      return .accepted(
        document: answer.document.id, storeDropped: answer.storeHint == "dropped")
    case 401, 403: throw .refusedToken
    case 413: return .refused(.tooLarge)
    case 415: return .refused(.notAnImage)
    case 422: return .refused(.invalid)
    default: throw .unwell
    }
  }

  private func request(_ path: String, method: String, isSigned: Bool = true) -> URLRequest {
    var request = URLRequest(url: connection.address.appending(path: "api/v1/\(path)"))
    request.httpMethod = method
    request.timeoutInterval = 15
    if isSigned {
      request.setValue("Bearer \(connection.token)", forHTTPHeaderField: "Authorization")
    }
    return request
  }

  private func ask(
    _ request: URLRequest, _ body: Data?
  ) async throws(ServerTrouble) -> (Data, HTTPURLResponse) {
    do { return try await exchange(request, body) } catch { throw .unreachable }
  }

  /// Keeps no cookies, cache or credentials, and follows no redirect: one would carry the
  /// token to an address that has proved nothing.
  public static let overTheNetwork: Exchange = { request, body in
    let (data, response) =
      if let body {
        try await session.upload(for: request, from: body)
      } else {
        try await session.data(for: request)
      }
    guard let response = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
    return (data, response)
  }

  private static let session = URLSession(
    configuration: .ephemeral, delegate: NoRedirects(), delegateQueue: nil)
}

private final class NoRedirects: NSObject, URLSessionTaskDelegate {
  func urlSession(
    _ session: URLSession, task: URLSessionTask,
    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest
  ) async -> URLRequest? { nil }
}

/// A receipt as `POST /receipts` takes it. Its name is never sent: it is only a label.
struct ReceiptForm {
  let contentType: String
  let retryKey: String
  let body: Data

  init(receipt: Receipt, newStore: NewStore? = nil, image: Data) {
    let id = receipt.id.uuidString.lowercased()
    let boundary = "receipt-\(id)"
    var fields = [("captured_at", receipt.scannedAt.formatted(.iso8601))]
    var key = id
    // A typed store has no id, and only names the receipt on this phone.
    if let store = receipt.store, let storeID = store.id?.uuidString.lowercased() {
      fields += [("store_id", storeID), ("store_source", store.source.rawValue)]
      // The server refuses a key it has seen with other fields, and a store can be changed
      // between two tries.
      key += "/\(storeID)/\(store.source.rawValue)"
    } else if let newID = receipt.store?.newStore?.uuidString.lowercased() {
      fields += [("new_store_id", newID)] + Self.details(of: newStore)
      key += "/new/\(newID)\(newStore == nil ? "/bare" : "")"
    }
    var body = Data()
    for (name, value) in fields {
      body += Data(
        "--\(boundary)\r\nContent-Disposition: form-data; name=\"\(name)\"\r\n\r\n\(value)\r\n".utf8
      )
    }
    body += Data(
      """
      --\(boundary)\r
      Content-Disposition: form-data; name="image"; filename="receipt.jpg"\r
      Content-Type: image/jpeg\r
      \r\n
      """.utf8)
    body += image
    body += Data("\r\n--\(boundary)--\r\n".utf8)
    contentType = "multipart/form-data; boundary=\(boundary)"
    retryKey = key
    self.body = body
  }

  /// The one time the phone's position is sent: it is where the new store is.
  private static func details(of store: NewStore?) -> [(String, String)] {
    var fields: [(String, String)] = []
    if let name = store?.name { fields.append(("new_store_name", name)) }
    if let place = store?.place {
      // About 10 cm, always with a point whatever the phone's language.
      let degrees = FloatingPointFormatStyle<Double>(locale: Locale(identifier: "en_US_POSIX"))
        .precision(.fractionLength(6)).grouping(.never)
      fields += [
        ("lat", place.latitude.formatted(degrees)), ("lon", place.longitude.formatted(degrees)),
        ("accuracy_m", String(Int(place.accuracy.rounded(.up)))),
      ]
    }
    return fields
  }
}
