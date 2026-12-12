// Renaming a chat from its menu: "Rename" turns the chat's title into a
// field, and Return sends `session.rename`. A chat's name may be taken away,
// so a field left empty sends no name, and the list goes back to the chat's
// first words. The same name sends nothing, and a name that did not go stays
// in the field.

import Foundation
import LinkRecords
import Observation

/// The rename of one chat.
@MainActor @Observable public final class ChatRename {
    /// The name in the title's field while the chat is renamed. Nil when
    /// the title is the name.
    public var renaming: String?
    /// The rename. None on the reader, which takes no act.
    public let control: ActControl<SessionRenameParams, SessionRenameReturns>?
    @ObservationIgnored private let session: SessionId

    /// The rename of a chat, with the source's act runner.
    public init(_ session: SessionId, acts: ActRunner?) {
        self.session = session
        control = acts?.control(for: Calls.sessionRename)
    }

    /// "Rename": the title becomes a field holding the name the owner gave
    /// it, or nothing when it has none.
    public func begin(from name: String?) {
        guard control != nil else { return }
        renaming = name ?? ""
    }

    /// Return in the title's field. The name goes without the spaces around
    /// it, and only spaces take the name away; the field closes once the
    /// service took it.
    public func save(over name: String?) async {
        guard let control, let typed = renaming?.trimmingCharacters(in: .whitespaces) else {
            return
        }
        let newName = typed.isEmpty ? nil : typed
        guard newName != name else {
            renaming = nil
            return
        }
        await control.press(SessionRenameParams(session: session, name: newName))
        if control.result != nil { renaming = nil }
    }

    /// Escape in the title's field: the name stays as it was.
    public func cancel() {
        renaming = nil
        control?.leave()
    }
}
