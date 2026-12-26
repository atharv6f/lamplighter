// Adding a fact in the owner's own words: the field in place under "Add a
// fact", what the fact is about, and whether only private chats see it. A
// fact added this way is used at once. The canvas draws the control and no
// form, so the form is the plainest one its own fields need.

import LinkRecords
import Observation

/// The form that adds a fact, open or not.
@MainActor @Observable public final class MemoryAdding {
    /// Whether the form is open.
    public var isOpen = false
    /// The fact as the owner typed it.
    public var text = ""
    /// What the fact is about. Most facts the owner adds are about them.
    public var kind = MemoryType.user
    /// Whether only private chats see it.
    public var isPrivate = false
    /// The fact whose words the form changes. None when it adds one.
    public var replaces: MemoryId?
    /// What the form opened with: nothing, or the fact that is changed.
    private var opened = ""
    /// The act, or nil on a source with no act runner.
    public let control: ActControl<MemoryAddParams, MemoryAddReturns>?

    /// The form of the source whose act runner this is.
    public init(acts: ActRunner?) {
        control = acts?.control(for: Calls.memoryAdd)
    }

    /// Whether there is a fact to add: words with more than spaces, which
    /// aren't those the form opened with.
    public var hasFact: Bool {
        text != opened && text.contains { !$0.isWhitespace }
    }

    /// The owner opened the form: it starts empty, or with the fact they
    /// change, so a small change is a few keys.
    public func open(with fact: String = "") {
        opened = fact
        text = fact
        kind = .user
        isPrivate = false
        replaces = nil
        isOpen = true
    }

    /// The owner pressed "Add". The form closes once the fact is saved, and
    /// keeps what was typed when it was not.
    public func add() async {
        guard let control, hasFact else { return }
        await control.press(
            MemoryAddParams(
                text: text, memoryType: kind, private: isPrivate, replaces: replaces))
        closeIfAdded()
    }

    /// The owner pressed "Try again" on an add with no answer: the same act
    /// goes again, and the form closes if the fact was saved.
    public func tryAgain() async {
        await control?.tryAgain()
        closeIfAdded()
    }

    private func closeIfAdded() {
        guard control?.result != nil else { return }
        isOpen = false
        text = ""
    }

    /// The owner pressed "Cancel": nothing is sent, and the form closes.
    public func cancel() {
        isOpen = false
        text = ""
    }
}
