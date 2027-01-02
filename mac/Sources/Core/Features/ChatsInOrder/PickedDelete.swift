// Deleting several chats, after one question for all of them: those picked,
// those of a folder, or every one. A chat that isn't finished can't be
// deleted, so it stays, and the question says how many do. Each goes by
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
    /// Which chats the owner asked for.
    private let group: ChatGroup
    /// How many of those stay, since they aren't finished.
    private let staying: Int
    /// The folder's name, when they are a folder's chats.
    private let folder: DeletableName?

    /// The deletion of these chats of a store, or nil for none. When none of
    /// them is finished they are all asked about, so that the service says why
    /// the first can't go.
    public init?(
        of chats: [Session], _ group: ChatGroup = .picked, folder: Folder? = nil,
        in store: Store, acts: ActRunner
    ) {
        guard !chats.isEmpty else { return nil }
        let finished = chats.filter(isFinished)
        let asked = finished.isEmpty ? chats : finished
        self.group = group
        self.folder = folder.map { .record(RecordText($0.name)) }
        staying = chats.count - asked.count
        left = asked.map { ChatDelete(of: $0, in: store, acts: acts) }
    }

    /// The chats, by how many.
    public var thing: Deletable {
        .chats(going ?? max(1, left.count(where: waits)), group, staying: staying)
    }

    /// The chats that wait to go.
    public var chats: [SessionId] {
        left.filter(waits).compactMap { chat in
            if case .chat(let session) = chat.thing { session } else { nil }
        }
    }

    /// The chat that can't go, or that did not, or else the folder, or the
    /// only chat there is. Nil for several, since the question is about them
    /// all.
    public var name: DeletableName? {
        if let stoppedAt { return stoppedAt.name }
        if let folder { return folder }
        guard case .chats(1, _, staying: _) = thing else { return nil }
        return (left.first(where: waits) ?? left[0]).name
    }

    /// The act of the chat it is at.
    public var control: ActControl<SessionDeleteParams, SessionDeleteReturns> { left[0].control }

    /// How far all of them are: done once none waits any more. When the answer for
    /// one came late, the deletion had stopped, and the rest wait for a new yes.
    public var state: ActState {
        guard control.state == .done, left.contains(where: waits) else { return control.state }
        return going == nil ? .ready : .sending
    }

    /// Why they can't be deleted yet, for the first that can't.
    public var notYet: AppWords? { notSaved?.notYet }

    /// Whether every chat went some other way, so nothing is left to ask.
    public var isPointless: Bool {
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
    /// With none waiting it stays at the last one that went, whose answer says
    /// that they are all done.
    private func next() -> ChatDelete? {
        guard let place = left.firstIndex(where: waits) else { return nil }
        left.removeFirst(place)
        return left[0]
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

/// Whether nothing goes on in a chat, or waits in it, and it has something
/// saved to delete.
private func isFinished(_ chat: Session) -> Bool {
    chat.state == .idle && chat.newestPos != nil
}
