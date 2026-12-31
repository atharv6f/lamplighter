// Deleting the chats picked, after one question for all of them. Each goes by
// the deletion of a chat alone, one after another. At the first that does not
// go it stops, and the question names that chat: those before it are deleted,
// and the same press again goes on from it.

import LinkRecords
import Observation
import Words

/// The deletion of several chats.
@MainActor @Observable public final class PickedDelete: Deletion {
    /// Those not deleted yet, never none: the last one stays when it is done.
    private var left: [ChatDelete]
    /// How many the owner said yes to, while that yes is being carried out.
    private var going: Int?

    /// The deletion of these chats of a store, or nil for none.
    public init?(of chats: [Session], in store: Store, acts: ActRunner) {
        guard !chats.isEmpty else { return nil }
        left = chats.map { ChatDelete(of: $0, in: store, acts: acts) }
    }

    /// The chats, by how many.
    public var thing: Deletable { .chats(going ?? max(1, left.count(where: waits))) }

    /// The chats that wait to go.
    public var chats: [SessionId] {
        left.filter(waits).compactMap { chat in
            if case .chat(let session) = chat.thing { session } else { nil }
        }
    }

    /// The chat that can't go, or that did not, or the only one there is. Nil
    /// for several, since the question is about them all.
    public var name: DeletableName? {
        if let stoppedAt { return stoppedAt.name }
        return thing == .chats(1) ? (left.first(where: waits) ?? left[0]).name : nil
    }

    /// The act of the chat it is at.
    public var control: ActControl<SessionDeleteParams, SessionDeleteReturns> { left[0].control }

    /// How far all of them are: done once the last is. When the answer for one
    /// came late, the deletion had stopped, and the rest wait for a new yes.
    public var state: ActState {
        guard left.count > 1, control.state == .done else { return control.state }
        return going == nil ? .ready : .sending
    }

    /// Why they can't be deleted yet, for the first that can't.
    public var notYet: AppWords? { notSaved?.notYet }

    /// Whether every chat went some other way, so nothing is left to ask.
    var isPointless: Bool {
        going == nil && control.state != .done && left.allSatisfy(\.isGone)
    }

    /// The owner said yes to all of them.
    public func delete() async {
        guard notYet == nil else { return }
        going = left.count(where: waits)
        defer { going = nil }
        while let chat = next() {
            await chat.delete()
            guard chat.control.state == .done else { return }
        }
    }

    /// The next chat that waits, which is then the one it is at. One deleted
    /// elsewhere meanwhile is passed over: asked for, it would only be refused.
    private func next() -> ChatDelete? {
        while left.count > 1, !waits(left[0]) { left.removeFirst() }
        return waits(left[0]) ? left[0] : nil
    }

    private func waits(_ chat: ChatDelete) -> Bool {
        chat.control.state != .done && !chat.isGone
    }

    private var notSaved: ChatDelete? { left.first { $0.notYet != nil && !$0.isGone } }

    private var stoppedAt: ChatDelete? {
        if let notSaved { return notSaved }
        switch control.state {
        case .ready, .sending, .done: return nil
        default: return left[0]
        }
    }
}
