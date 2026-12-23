// Renaming a chat, in its title or in its row of the side menu: "Rename" turns
// the name into a field holding the name shown, and Return sends
// `session.rename`. A chat's name may be taken away, so Return in an empty
// field sends no name, and the list goes back to the chat's first words. The
// same name, or the first words left as they were offered, sends nothing, and
// a name that did not go stays in the field. Going elsewhere saves what was
// typed, as in the Finder.

import Foundation
import LinkRecords
import Observation

/// The rename of one chat.
@MainActor @Observable public final class ChatRename {
    /// The name in the field while the chat is renamed. Nil when the name
    /// is shown as itself.
    public var renaming: String?
    /// The rename. None on the reader, which takes no act.
    public let control: ActControl<SessionRenameParams, SessionRenameReturns>?
    @ObservationIgnored private let session: SessionId
    /// The first words the field was opened with, for a chat with no name.
    @ObservationIgnored private var firstWordsOffered: String?

    /// The rename of a chat, with the source's act runner.
    public init(_ session: SessionId, acts: ActRunner?) {
        self.session = session
        control = acts?.control(for: Calls.sessionRename)
    }

    /// "Rename": the name becomes a field holding the name shown: the name
    /// the owner gave it, else its first words when a reader can see every
    /// character of them, else nothing.
    public func begin(from shown: Session) {
        guard control != nil else { return }
        firstWordsOffered = shown.name == nil ? shown.firstWords.flatMap(fieldWords) : nil
        renaming = shown.name ?? firstWordsOffered ?? ""
    }

    /// Return in the field. The name goes without the spaces around
    /// it, and only spaces take the name away; the field closes once the
    /// service took it.
    public func save(over name: String?) async {
        guard let control, let typed = renaming?.trimmingCharacters(in: .whitespaces) else {
            return
        }
        let newName = typed.isEmpty ? nil : typed
        guard newName != name, typed != firstWordsOffered else {
            renaming = nil
            return
        }
        await control.press(SessionRenameParams(session: session, name: newName))
        if control.result != nil { renaming = nil }
    }

    /// The owner went elsewhere with the field open. What was typed is
    /// saved, but an emptied field changes nothing: only Return takes a name
    /// away. A rename already on its way is left to end by itself.
    public func leave(over name: String?) async {
        guard let control, control.state.isAtAnEnd, let typed = renaming else { return }
        if typed.trimmingCharacters(in: .whitespaces).isEmpty {
            cancel()
        } else {
            await save(over: name)
        }
    }

    /// Escape in the field: the name stays as it was.
    public func cancel() {
        renaming = nil
        control?.leave()
    }
}

/// The first words as a field holds them: on one line, with no spaces
/// around them. None when they hold a character a reader cannot see, which
/// the field would carry into the name unseen.
private func fieldWords(_ words: MarkedText) -> String? {
    guard unseenCount(in: words) == 0 else { return nil }
    let oneLine = words.text.replacingOccurrences(of: "\r\n", with: " ")
        .replacingOccurrences(of: "\n", with: " ")
    return oneLine.trimmingCharacters(in: .whitespaces)
}
