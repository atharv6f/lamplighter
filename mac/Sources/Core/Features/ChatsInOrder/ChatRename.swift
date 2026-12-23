// Renaming a chat, in its title or in its row of the side menu: "Rename" turns
// the name into a field holding the name shown, and Return sends
// `session.rename`. A chat's name may be taken away, so Return in an emptied
// field sends no name, and the list goes back to the chat's first words. A
// field left as it opened sends nothing, so it never undoes a name given
// from elsewhere meanwhile. Going elsewhere saves what was typed, as in the
// Finder, and a name that did not go stays in the field.

import Foundation
import LinkRecords
import Observation

/// Where the field a chat is renamed in is.
public enum ChatRenamePlace: Sendable {
    /// At the top of the chat's page, in place of its title.
    case title
    /// In the side menu, in place of the chat's row.
    case row
}

/// The rename of one chat, from "Rename" until its field closes. The window
/// keeps it, so it outlives the field: what was typed is still there when the
/// service sends the chats again, and so is a name that did not go.
@MainActor @Observable public final class ChatRename {
    /// The chat being renamed.
    public let session: SessionId
    /// Where the owner opened the field.
    public private(set) var place: ChatRenamePlace
    /// The name in the field.
    public var typed: String
    /// Whether the field takes the keyboard as it is drawn. Only the owner's
    /// "Rename" gives it: a field that comes back by itself must not take the
    /// keys of the page the owner is typing in.
    public private(set) var takesTheKeyboard = true
    /// The act that saves the name.
    public let control: ActControl<SessionRenameParams, SessionRenameReturns>
    /// What the field held as it opened.
    @ObservationIgnored private let openedWith: String
    /// Whether the field closed with nothing sent.
    private var wasDropped = false

    /// The field holds the name shown: the name the owner gave the chat, else
    /// its first words when a reader can see every character of them, else
    /// nothing.
    init(of shown: Session, in place: ChatRenamePlace, acts: ActRunner) {
        session = shown.id
        self.place = place
        let name = shown.name ?? shown.firstWords.flatMap(fieldWords) ?? ""
        openedWith = name
        typed = name
        control = acts.control(for: Calls.sessionRename)
    }

    /// Whether the field is closed: the service took the name, by whichever
    /// send, or the owner dropped it or asked to see what was saved instead.
    public var isOver: Bool {
        wasDropped || control.result != nil || control.state == .ended(.forgotten)
    }

    /// Whether the name was sent and is not saved, as far as the app knows.
    var didNotGo: Bool {
        switch control.state {
        case .refused, .notConfirmed, .confirming, .ended: true
        case .ready, .sending, .proving, .done: false
        }
    }

    /// Return in the field. The name goes without the spaces around it, and
    /// only spaces take the name away.
    public func save() async {
        guard control.state.isAtAnEnd else { return }
        let name = typed.trimmingCharacters(in: .whitespaces)
        guard name != openedWith else { return cancel() }
        await control.press(
            SessionRenameParams(session: session, name: name.isEmpty ? nil : name))
    }

    /// The owner went elsewhere with the field open. What was typed is
    /// saved, but an emptied field changes nothing: only Return takes a name
    /// away. A rename already on its way is left to end by itself.
    public func leave() async {
        guard !isOver, control.state.isAtAnEnd else { return }
        if typed.trimmingCharacters(in: .whitespaces).isEmpty {
            cancel()
        } else {
            await save()
        }
    }

    /// Escape in the field: the name stays as it was.
    public func cancel() {
        wasDropped = true
        control.leave()
    }

    /// The owner pressed "Rename" again, here or in the other place. The
    /// field goes there with what was typed.
    func open(in place: ChatRenamePlace) {
        self.place = place
        takesTheKeyboard = true
    }

    /// The field is no longer drawn. Should it come back, it comes back by
    /// itself.
    public func fieldWent() {
        takesTheKeyboard = false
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
