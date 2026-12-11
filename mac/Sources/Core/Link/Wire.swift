// The JSON-RPC 2.0 shapes of the link's lines, as the client writes and
// reads them.

import Foundation
import LinkRecords

/// A call, as the client writes it.
struct WireCall<Params: Encodable>: Encodable {
    let jsonrpc = "2.0"
    let id: Int
    let method: String
    let params: Params
}

/// The first reading of a line from the service: enough to know whether it
/// answers a call or is a message. It fails on a line that is not a JSON
/// object, and on an `id` that is not a whole number.
struct WireHead: Decodable {
    let id: Int?
    let method: String?
}

/// An answer, read once its call's type is known.
struct WireAnswer<Returns: Decodable>: Decodable {
    let result: Returns?
    let error: WireError?
}

/// A refusal's JSON-RPC error. Its `data` holds what the app decides from.
struct WireError: Decodable {
    let data: ErrorData?
}

/// The bytes of a call's line, with its line feed.
func wireLine(_ call: some Encodable) -> [UInt8]? {
    guard let data = try? JSONEncoder().encode(call) else { return nil }
    return Array(data) + [10]
}
