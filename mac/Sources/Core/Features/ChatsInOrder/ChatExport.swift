// Exporting a chat, from its menu: the side panel holds the field "Export
// to", and "Export" sends `session.export` with the folder as typed and a
// leading ~ made into the owner's home folder. The contract speaks of a file panel; the field is
// drawn instead, so the gallery can draw it. Nothing leaves the Mac.

import Foundation
import LinkRecords
import Observation

/// The folder in the field "Export to" when an export opens.
public let chatExportFirstFolder = "~/Lamplighter exports"

/// The folder sent for the field's text: the text as typed, with a leading
/// `~` made into the owner's home folder. With no home folder known, the
/// text goes as typed and the service checks it.
public func chatExportFolderSent(_ typed: String, home: String?) -> String {
    guard let home, typed == "~" || typed.hasPrefix("~/") else { return typed }
    return home + typed.dropFirst()
}

/// The panel that exports one chat.
@MainActor @Observable public final class ChatExport {
    /// The folder in the field "Export to", as typed.
    public var folder = chatExportFirstFolder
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
            SessionExportParams(session: session, to: chatExportFolderSent(folder, home: home)))
    }
}
