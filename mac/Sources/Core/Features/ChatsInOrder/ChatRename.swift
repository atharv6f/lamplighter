// Renaming a chat, in its title or in its row of the side menu: "Rename" turns
// the name into a field holding the name shown, and Return sends
// `session.rename`. A chat's name may be taken away, so Return in an emptied
// field sends no name, and the list goes back to the chat's first words. A
// field left as it opened sends nothing, so it never undoes a name given
// from elsewhere meanwhile. Going elsewhere saves what was typed, as in the
// Finder, and a name that did not go stays in the field, as does one typed
// on after the last was sent.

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
    /// How many times the owner pressed "Rename" with the field open or
    /// opening. Each one gives the field the keyboard.
    public private(set) var timesOpened = 1
    /// Whether the field takes the keyboard as it is drawn. One that comes
    /// back by itself does not: the owner may be typing in the page.
    public private(set) var takesTheKeyboard = true
    /// The act that saves the name.
    public let control: ActControl<SessionRenameParams, SessionRenameReturns>
    /// What the field held as it opened.
    @ObservationIgnored private let openedWith: String
    /// The name last sent, empty when it was to take the name away.
    private var sent: String?
    /// Whether the owner dropped the rename, or left the field as it opened.
    private var wasDropped = false
    /// How many fields for it are drawn now. Two for a moment, while it goes
    /// from one place to another.
    @ObservationIgnored private var fields = 0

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

    /// Whether the field is closed: the service took the name in it, by
    /// whichever send, or the owner dropped it or asked to see what was saved
    /// instead.
    public var isOver: Bool {
        let settled = control.result != nil || control.state == .ended(.forgotten)
        return wasDropped || (settled && name == sent)
    }

    /// Whether a name was sent and the one in the field is not saved, as far
    /// as the app knows.
    var didNotGo: Bool {
        switch control.state {
        case .refused, .notConfirmed, .confirming, .ended, .done: !isOver
        case .ready, .sending, .proving: false
        }
    }

    /// The name in the field, without the spaces around it.
    private var name: String {
        typed.trimmingCharacters(in: .whitespaces)
    }

    /// Return in the field. An empty one takes the name away.
    public func save() async {
        guard control.state.isAtAnEnd else { return }
        guard sent != nil || name != openedWith else { return cancel() }
        sent = name
        await control.press(
            SessionRenameParams(session: session, name: name.isEmpty ? nil : name))
    }

    /// The owner went elsewhere with the field open. What was typed is
    /// saved, but an emptied field changes nothing: only Return takes a name
    /// away. A name that was sent and did not go is not sent again by this,
    /// and one on its way is left to end by itself.
    public func leave() async {
        guard !isOver, control.state.isAtAnEnd, name != sent else { return }
        if name.isEmpty {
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
        timesOpened += 1
        takesTheKeyboard = true
    }

    /// A field for the name is drawn.
    public func fieldCame() {
        fields += 1
    }

    /// A field for the name is no longer drawn.
    public func fieldWent() {
        fields -= 1
    }

    /// Whether a field for the name is drawn anywhere.
    public var isDrawn: Bool {
        fields > 0
    }

    /// No field is drawn now, so the next one comes back by itself.
    public func hasNoField() {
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
