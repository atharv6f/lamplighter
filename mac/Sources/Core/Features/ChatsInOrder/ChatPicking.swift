// Picking several chats in the side menu, and moving those picked. "Pick" puts
// a tick box before every chat, whichever folder it is in, and "Move",
// "Delete" and "Cancel" under them. Each chat picked is moved or deleted by
// the same act as a chat alone, one after another, so the service decides
// about each.

import LinkRecords
import Observation

/// Which chats of a window are picked.
@MainActor @Observable public final class ChatPicking {
    /// Whether the side menu shows its tick boxes.
    public private(set) var isOn: Bool
    private var ticked: Set<SessionId>

    /// Not picking, or, in a picture, with these ticked.
    init(ticked: [SessionId]? = nil) {
        isOn = ticked != nil
        self.ticked = Set(ticked ?? [])
    }

    /// "Pick" was pressed: starts with none ticked, or stops.
    public func pressPick() {
        if isOn { end() } else { isOn = true }
    }

    /// Stops picking, and forgets what was ticked.
    public func end() {
        isOn = false
        ticked = []
    }

    /// Ticks a chat, or takes its tick away.
    public func toggle(_ chat: SessionId) {
        ticked.formSymmetricDifference([chat])
    }

    /// Takes a chat's tick away, once it is where the owner wanted it.
    func untick(_ chat: SessionId) {
        ticked.remove(chat)
    }

    /// Whether a chat is ticked.
    public func isTicked(_ chat: SessionId) -> Bool { ticked.contains(chat) }

    /// The chats ticked, in the order they are listed. One that went
    /// meanwhile, as when it was deleted on the phone, is no longer among them.
    public func ticked(among listed: [SideChat]) -> [SessionId] {
        listed.map(\.id).filter(ticked.contains)
    }
}

/// The move of the chats picked into a folder, or out of theirs.
@MainActor @Observable public final class PickedMove {
    /// The filing of the chat it is at.
    public let control: ActControl<SessionFileParams, SessionFileReturns>
    /// Whether it is on its way through the chats.
    public private(set) var isGoing = false
    @ObservationIgnored private let store: Store
    /// The chats it has still to file, the one it is at first, and where.
    @ObservationIgnored private var left: [SessionId] = []
    @ObservationIgnored private var into: FolderId?

    /// A move of chats of this store.
    public init(in store: Store, acts: ActRunner) {
        self.store = store
        control = acts.control(for: Calls.sessionFile)
    }

    /// Files each chat in the folder, or in none, and takes its tick away. It
    /// stops at the first that was not filed, so the ticks left are what the
    /// same press goes on with. With none left, picking ends.
    public func file(_ chats: [SessionId], in folder: FolderId?, picked picking: ChatPicking) async
    {
        left = chats
        into = folder
        await goOn(picking)
    }

    /// The act came to a new state. An answer that was lost may come after the
    /// move stopped for it: that chat is filed then, and the move goes on.
    public func came(picked picking: ChatPicking) async {
        guard !isGoing, control.state == .done, let filed = left.first else { return }
        picking.untick(filed)
        left.removeFirst()
        await goOn(picking)
    }

    private func goOn(_ picking: ChatPicking) async {
        isGoing = true
        defer { isGoing = false }
        // A chat whose tick was taken away meanwhile stays where it is.
        while let chat = left.first {
            if picking.isTicked(chat), let now = store.sessions[chat], now.folder != into {
                await control.press(SessionFileParams(session: chat, folder: into))
                guard control.state == .done else { return }
            }
            picking.untick(chat)
            left.removeFirst()
        }
        picking.end()
    }
}
