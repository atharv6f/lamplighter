// Exporting a chat, from its menu: the side panel holds the same field
// "Export to" that deleting a chat draws, and "Export" sends
// `session.export` with the folder as typed and a leading ~ made into the
// owner's home folder. The contract speaks of a file panel; the field is
// drawn instead, so the gallery can draw it. Nothing leaves the Mac.

import Foundation
import LinkRecords
import Observation

/// The panel that exports one chat.
@MainActor @Observable public final class ChatExport {
    /// The folder in the field "Export to", as typed.
    public var folder = chatDeleteFirstFolder
    /// The export. None on the reader, which takes no act.
    public let control: ActControl<SessionExportParams, SessionExportReturns>?
    @ObservationIgnored private let session: SessionId
    @ObservationIgnored private let home: String?

    /// The panel of a chat. `home` is the owner's home folder, nil when it
    /// could not be read.
    public init(_ session: SessionId, home: String?, acts: ActRunner?) {
        self.session = session
        self.home = home
        control = acts?.control(for: Calls.sessionExport)
    }

    /// Whether "Export" can be pressed: there is an act runner and a folder
    /// to write to.
    public var canExport: Bool {
        control != nil && !folder.isEmpty
    }

    /// The path the service wrote, once it has.
    public var written: String? {
        control?.result?.path
    }

    /// "Export". The service asks for a press of its card first.
    public func export() async {
        guard canExport, let control else { return }
        await control.press(
            SessionExportParams(session: session, to: chatDeleteFolderSent(folder, home: home)))
    }
}
