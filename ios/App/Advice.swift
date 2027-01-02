import CaptureKit
import SwiftUI

// What each thing that can go wrong is called, and what to do about it.

extension ConnectionError {
  var advice: LocalizedStringKey {
    switch self {
    case .notACode: "That isn't a Kitchen ERP connection code."
    case .newerVersion: "This code is from a newer server. Update the app first."
    case .thisDevice:
      "This code holds an address that only works on the server itself. In Connect a phone, change the address to the server's name or number on your home network, then make a new code."
    case .notPrivate:
      "The server's address is outside your home network and isn't encrypted. Use an https address."
    }
  }
}

extension SyncModel.Joining.Problem {
  var advice: LocalizedStringKey {
    switch self {
    case .absent(let absence): absence.advice
    case .server(.refusedToken): "The server no longer accepts this code. Make a new one."
    case .server(.unknownPhone):
      "A Kitchen ERP server answered, but it doesn't know this phone's code. Make a new one."
    case .server(.unwell): "The server answered with an error. Try again in a moment."
    case .server(let trouble): trouble.advice(nil)
    case .notKept: "The connection couldn't be kept on this phone. Try again."
    }
  }
}

extension Absence {
  var advice: LocalizedStringKey {
    switch self {
    case .noWiFi: "This phone isn't on Wi-Fi. Join your home network, then try again."
    case .notAllowed:
      "iOS is keeping Receipts off your local network. Turn on Local Network for Receipts in the Settings app."
    case .nameNotFound:
      "No server by that name was found. Check that the phone is on your home Wi-Fi and the server is on."
    case .noAnswer:
      "Nothing answered at the server's address. Check that the phone is on your home Wi-Fi and the server is running."
    }
  }
}

extension ServerTrouble {
  /// A few words for the list. Being out is normal, so it isn't shown as a fault.
  func summary(_ absence: Absence?) -> LocalizedStringKey {
    switch self {
    case .unreachable: absence == .notAllowed ? "Local Network is off" : "Waiting for home"
    case .stranger: "Not your server"
    case .refusedToken, .unknownPhone: "Connect again to send"
    case .unwell: "The server had a problem"
    }
  }

  func advice(_ absence: Absence?) -> LocalizedStringKey {
    switch self {
    case .unreachable: (absence ?? .noAnswer).advice
    case .stranger:
      "Something else answered at the server's address, so nothing was sent to it. The server may have a new address."
    case .refusedToken:
      "The server no longer accepts this phone. Disconnect, then scan a new code. Your receipts are safe."
    case .unknownPhone:
      "The server doesn't know this phone. Its access was probably removed there. Disconnect, then scan a new code. Your receipts are safe."
    case .unwell: "The server answered with an error. Receipts are kept and tried again."
    }
  }
}
