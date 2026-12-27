// Changing a fact's words: the field in the fact's place under "Change". What
// is typed takes the fact's place in one act, so a change that fails leaves
// the fact as it was.

import LinkRecords
import Observation

/// The field that changes a fact, open or not.
@MainActor @Observable public final class MemoryCorrecting {
    /// Whether the field is open.
    public private(set) var isOpen = false
    /// The fact as the owner typed it.
    public var text = ""
    /// The fact the field opened with.
    private var opened: MemoryFactPage?
    /// The act, or nil on a source with no act runner.
    public let control: ActControl<MemoryAddParams, MemoryAddReturns>?

    init(acts: ActRunner?) {
        control = acts?.control(for: Calls.memoryAdd)
    }

    /// Whether there is something to save: words with more than spaces, which
    /// aren't those the field opened with.
    public var hasChange: Bool {
        text != opened?.text.text && text.contains { !$0.isWhitespace }
    }

    /// The owner pressed "Change": the field holds the fact's words, so a
    /// small change is a few keys.
    public func open(on fact: MemoryFactPage) {
        opened = fact
        // Saving the start of a fact in its place would lose the rest.
        text = fact.text.cut ? "" : fact.text.text
        isOpen = true
    }

    /// The owner pressed "Save". The new fact is about the same thing, and
    /// private if the old one is. The field closes once it is saved, and keeps
    /// what was typed when it was not. It gives the new fact.
    public func save() async -> MemoryId? {
        guard let control, let opened, hasChange else { return nil }
        await control.press(
            MemoryAddParams(
                text: text, memoryType: opened.kind, private: opened.isPrivate,
                replaces: opened.id))
        return closeIfSaved()
    }

    /// The owner pressed "Try again" on a save with no answer: the same act
    /// goes again.
    public func tryAgain() async -> MemoryId? {
        await control?.tryAgain()
        return closeIfSaved()
    }

    private func closeIfSaved() -> MemoryId? {
        guard let saved = control?.result else { return nil }
        cancel()
        return saved.fact.id
    }

    /// The owner pressed "Cancel": nothing is sent, and the field closes.
    public func cancel() {
        isOpen = false
        text = ""
    }
}
