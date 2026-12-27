// Answers held for reads, for a picture drawn with no link: a read one of
// them fits is never sent, and the screens that name it have the answer at
// once, whether or not they opened it.

import Foundation
import LinkRecords

/// An answer that stands for a read.
public struct HeldAnswer: Sendable {
    /// How the read is answered.
    public enum Answer: Sendable {
        /// With this result.
        case result(Json)
        /// With this refusal.
        case refused(ErrorData)
        /// Never: the read stays loading.
        case never
    }

    /// The call's name.
    public let method: String
    /// The params it answers. A read fits when each of them is among the
    /// read's own, so none at all fits every read of the call.
    public let params: [String: Json]
    /// The answer.
    public let answer: Answer

    /// Makes the value.
    public init(method: String, params: [String: Json], answer: Answer) {
        self.method = method
        self.params = params
        self.answer = answer
    }
}

extension ReadLoader {
    /// Holds answers for reads that keep their answer. The first that fits a
    /// read answers it. A single read that fills the store is not held: what
    /// it would bring is put in the store itself. A list that fills the store
    /// is held, but only as where it ends, since its records are in the
    /// store too.
    public func holdAnswers(_ answers: [HeldAnswer]) {
        heldAnswers = answers
    }

    /// Sends a read once, whose answer no screen holds: a later piece of a
    /// long one, or what is behind a number that was pressed.
    func readOnce<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params) async
        -> CallAnswer<Returns>
    {
        guard let held = heldAnswer(call, params) else {
            return await client.read(call, params) { _ in }
        }
        return switch held.state(as: Returns.self) {
        case .loaded(let answer): .answered(answer)
        case .failed(.refused(let error)): .refused(error)
        default: .noAnswer
        }
    }

    /// The held answer that fits the read, if it keeps its answer.
    func heldAnswer<Params: Encodable, Returns>(
        _ call: Call<Params, Returns>, _ params: Params
    ) -> HeldAnswer? {
        guard !(Returns.self is any StoreFilling.Type) else { return nil }
        return heldAnswerFitting(call, params)
    }

    /// The held answer that fits the read, whatever the read does with it.
    func heldAnswerFitting<Params: Encodable, Returns>(
        _ call: Call<Params, Returns>, _ params: Params
    ) -> HeldAnswer? {
        guard !heldAnswers.isEmpty, case .object(let given) = encodedJson(params)
        else { return nil }
        return heldAnswers.first { held in
            held.method == call.row.name && held.params.allSatisfy { given[$0.key] == $0.value }
        }
    }
}

extension HeldAnswer {
    /// What a screen has of the read this answer stands for.
    func state<Returns: Decodable>(as _: Returns.Type) -> ReadState<Returns> {
        switch answer {
        case .never: return .loading
        case .refused(let error): return .failed(.refused(error))
        case .result(let result):
            guard let data = try? JSONEncoder().encode(result),
                let decoded = try? JSONDecoder().decode(Returns.self, from: data)
            else { return .failed(.notReadable) }
            return .loaded(decoded)
        }
    }

    /// The list a list's answer stands for: its one page, with more to read
    /// when the page says where the next starts.
    func listState<Returns: PagedReturns>(as _: Returns.Type) -> ReadState<PagedList<Returns>> {
        switch state(as: Returns.self) {
        case .notAsked: return .notAsked
        case .loading: return .loading
        case .failed(let failure): return .failed(failure)
        case .loaded(let page):
            return .loaded(PagedList(pages: [page], more: page.next == nil ? .end : .ready))
        }
    }
}

extension HeldAnswer {
    /// What a screen has of a list that fills the store, whose records a
    /// picture put in the store itself: only whether the list ends there.
    func storeListState() -> ReadState<PagedList<InTheStore>> {
        switch answer {
        case .never: return .loading
        case .refused(let error): return .failed(.refused(error))
        case .result(let result):
            guard case .object(let fields) = result else { return .failed(.notReadable) }
            let ends = (fields["next"] ?? .null) == .null
            return .loaded(PagedList(pages: [InTheStore()], more: ends ? .end : .ready))
        }
    }
}

/// The params as the link would send them.
private func encodedJson(_ value: some Encodable) -> Json {
    guard let data = try? JSONEncoder().encode(value),
        let json = try? JSONDecoder().decode(Json.self, from: data)
    else { return .null }
    return json
}
