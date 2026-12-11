// The link client's one function for acts. Only the act runner calls it, so
// no act leaves the app without a request id made at the press.

import LinkRecords

/// An act's params as sent: the fields the view handed over, and beside them
/// the two every act carries, `request_id` and, on a confirmed send,
/// `confirm`. The generated params leave those two out, so a view cannot
/// fill them in.
struct ActParams<Params: Encodable>: Encodable {
    let params: Params
    let request: RequestId
    let confirm: Confirm?

    private enum CodingKeys: String, CodingKey {
        case request = "request_id"
        case confirm
    }

    /// Writes the view's fields, then the two the runner adds, into one
    /// object. A second keyed container of the same encoder writes into the
    /// object the first one made.
    func encode(to encoder: any Encoder) throws {
        try params.encode(to: encoder)
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(request, forKey: .request)
        try container.encodeIfPresent(confirm, forKey: .confirm)
    }
}

extension LinkClient {
    /// Sends one act with its request id, and its confirmation when it has
    /// one. `apply` takes the result also when it comes after the call's
    /// time ran out.
    func sendAct<Params, Returns>(
        _ act: Call<Params, Returns>, _ params: Params, request: RequestId, confirm: Confirm?,
        apply: @escaping @MainActor (Returns) -> Void
    ) async -> CallAnswer<Returns> {
        await send(
            act.row.name, ActParams(params: params, request: request, confirm: confirm),
            apply: apply)
    }
}
