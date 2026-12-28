// The presence check against its port's checks, with the Mac's prompt
// replaced by one the test answers, and the reading of what macOS answered.
// No test here shows a real prompt: only a person can answer one.

import LocalAuthentication
import PortChecks
import Ports
import Synchronization
import Testing

@testable import MacAdapters

/// The prompts shown, and how each is answered: with the scripted end for
/// its step, or, with none, held up until it is taken back.
private final class PresencePromptBook: Sendable {
    private struct Pages {
        var made = 0
        var shown: [PresenceStep] = []
        var reasons: [String] = []
        var takenBack = 0
    }
    private let pages = Mutex(Pages())
    private let script: [PresenceStep: [PresencePromptEnd]]

    init(_ script: [PresenceStep: [PresencePromptEnd]] = [:]) {
        self.script = script
    }

    var made: Int { pages.withLock { $0.made } }
    var shown: [PresenceStep] { pages.withLock { $0.shown } }
    var reasons: [String] { pages.withLock { $0.reasons } }
    var takenBack: Int { pages.withLock { $0.takenBack } }

    /// Notes a prompt, and gives its scripted end, or nil to hold it up.
    func show(_ step: PresenceStep, reason: String) -> PresencePromptEnd? {
        pages.withLock { pages in
            let earlier = pages.shown.filter { $0 == step }.count
            pages.shown.append(step)
            pages.reasons.append(reason)
            let ends = script[step] ?? []
            return earlier < ends.count ? ends[earlier] : nil
        }
    }

    func noteMade() {
        pages.withLock { $0.made += 1 }
    }

    func noteTakenBack() {
        pages.withLock { $0.takenBack += 1 }
    }

    /// Waits until this many prompts have been shown.
    func untilShown(_ count: Int) async {
        while shown.count < count {
            await Task.yield()
        }
    }
}

/// A prompt that never answers, not when it is taken back either.
private final class SilentPresencePrompt: PresencePrompt {
    let book: PresencePromptBook

    init(book: PresencePromptBook) {
        self.book = book
    }

    func show(
        _ step: PresenceStep, reason: String, reply: @escaping @Sendable (PresencePromptEnd) -> Void
    ) {
        _ = book.show(step, reason: reason)
    }

    func takeBack() {
        book.noteTakenBack()
    }
}

/// A prompt the book answers. One taken back while it is up ends cancelled.
private final class ScriptedPresencePrompt: PresencePrompt {
    let book: PresencePromptBook
    private var held: (@Sendable (PresencePromptEnd) -> Void)?

    init(book: PresencePromptBook) {
        self.book = book
    }

    func show(
        _ step: PresenceStep, reason: String, reply: @escaping @Sendable (PresencePromptEnd) -> Void
    ) {
        if let end = book.show(step, reason: reason) {
            reply(end)
        } else {
            held = reply
        }
    }

    func takeBack() {
        book.noteTakenBack()
        held?(.cancelled)
        held = nil
    }
}

private func check(_ book: PresencePromptBook) -> TouchPresence {
    TouchPresence {
        book.noteMade()
        return ScriptedPresencePrompt(book: book)
    }
}

@Test(.timeLimit(.minutes(1))) func thePresenceCheckPassesThePresenceChecks() async {
    let book = PresencePromptBook()
    let presence = check(book)
    let asked = Mutex(0)
    await checkPresenceCheck(presence) {
        let count = asked.withLock {
            $0 += 1
            return $0
        }
        await book.untilShown(count)
    }
}

@Test(.timeLimit(.minutes(1))) func anAskTakenBackEndsAlsoWhenMacOSNeverAnswers() async {
    let book = PresencePromptBook()
    let presence = TouchPresence { SilentPresencePrompt(book: book) }
    async let answer = presence.ask(reason: "Push to site-tools")
    await book.untilShown(1)
    await presence.stopAsking()
    #expect(await answer == .cancelled)
    #expect(book.takenBack == 1)
}

@Test(.timeLimit(.minutes(1))) func aTouchIsConfirmedByTouchID() async {
    let book = PresencePromptBook([.touchID: [.confirmed]])
    #expect(await check(book).ask(reason: "Push to site-tools") == .confirmedByTouchID)
    #expect(book.shown == [.touchID])
    #expect(book.reasons == ["Push to site-tools"])
}

@Test(.timeLimit(.minutes(1))) func usePasswordAsksForThePasswordAlone() async {
    let book = PresencePromptBook([.touchID: [.passwordInstead], .password: [.confirmed]])
    #expect(await check(book).ask(reason: "Made-up reason") == .confirmedByPassword)
    #expect(book.shown == [.touchID, .password])
}

@Test(.timeLimit(.minutes(1))) func aCancelledTouchIDPromptAsksNoMore() async {
    let book = PresencePromptBook([.touchID: [.cancelled], .password: [.confirmed]])
    #expect(await check(book).ask(reason: "Made-up reason") == .cancelled)
    #expect(book.shown == [.touchID])
}

@Test(.timeLimit(.minutes(1))) func aCancelledPasswordPromptIsCancelled() async {
    let book = PresencePromptBook([.touchID: [.passwordInstead], .password: [.cancelled]])
    #expect(await check(book).ask(reason: "Made-up reason") == .cancelled)
}

@Test(.timeLimit(.minutes(1))) func aMacWithNoPasswordCannotAsk() async {
    let book = PresencePromptBook([.touchID: [.passwordInstead], .password: [.cannotAsk]])
    #expect(await check(book).ask(reason: "Made-up reason") == .notPossible)
    let none = PresencePromptBook([.touchID: [.cannotAsk]])
    #expect(await check(none).ask(reason: "Made-up reason") == .notPossible)
    #expect(none.shown == [.touchID])
}

@Test(.timeLimit(.minutes(1))) func thePasswordCanBeAskedForAlone() async {
    let book = PresencePromptBook([.password: [.confirmed, .cancelled, .cannotAsk]])
    let presence = check(book)
    #expect(await presence.askForPassword(reason: "Made-up reason") == .confirmedByPassword)
    #expect(await presence.askForPassword(reason: "Made-up reason") == .cancelled)
    #expect(await presence.askForPassword(reason: "Made-up reason") == .notPossible)
    #expect(book.shown == [.password, .password, .password])
}

@Test(.timeLimit(.minutes(1))) func eachAskShowsNewPrompts() async {
    let book = PresencePromptBook([.touchID: [.confirmed, .confirmed]])
    let presence = check(book)
    #expect(await presence.ask(reason: "First") == .confirmedByTouchID)
    #expect(await presence.ask(reason: "Second") == .confirmedByTouchID)
    #expect(book.shown == [.touchID, .touchID])
    #expect(book.made == 2, "a prompt was used for two asks")
}

@Test(.timeLimit(.minutes(1))) func aStoppedTouchIDPromptShowsNoPassword() async {
    // The Touch ID prompt is up, then stopped, and its "use password" was
    // already on its way: it must not bring up the second prompt.
    let made = Mutex(0)
    let presence = TouchPresence {
        made.withLock { $0 += 1 }
        return LatePresencePrompt(lateEnd: .passwordInstead)
    }
    let asking = Task { await presence.ask(reason: "Made-up reason") }
    while made.withLock({ $0 }) == 0 {
        await Task.yield()
    }
    await presence.stopAsking()
    #expect(await asking.value == .cancelled)
    #expect(made.withLock { $0 } == 1, "a second prompt was shown")
}

/// A Touch ID prompt that answers only after it was taken back, as a reply
/// already on its way when the stop came would: "confirmed" unless told
/// otherwise. A password prompt, which should never be shown after a stop,
/// confirms at once, so a test that shows one fails rather than waits.
private final class LatePresencePrompt: PresencePrompt {
    private let lateEnd: PresencePromptEnd
    private var held: (@Sendable (PresencePromptEnd) -> Void)?

    init(lateEnd: PresencePromptEnd = .confirmed) {
        self.lateEnd = lateEnd
    }

    func show(
        _ step: PresenceStep, reason: String, reply: @escaping @Sendable (PresencePromptEnd) -> Void
    ) {
        if step == .password {
            reply(.confirmed)
        } else {
            held = reply
        }
    }

    func takeBack() {
        held?(lateEnd)
        held = nil
    }
}

@Test(.timeLimit(.minutes(1))) func aConfirmationThatCameAfterTheStopCountsForNothing() async {
    let presence = TouchPresence { LatePresencePrompt() }
    let asking = Task { await presence.ask(reason: "Made-up reason") }
    // Give the ask time to put its prompt up.
    for _ in 0..<100 { await Task.yield() }
    await presence.stopAsking()
    #expect(await asking.value == .cancelled)
}

@Test func onlyAnExplicitSuccessConfirms() {
    #expect(presencePromptEnd(.touchID, confirmed: true, code: nil) == .confirmed)
    #expect(presencePromptEnd(.password, confirmed: true, code: nil) == .confirmed)
    // A success that also carries an error is not an explicit success.
    #expect(presencePromptEnd(.touchID, confirmed: true, code: .authenticationFailed) == .cancelled)
    // No success and no error.
    #expect(presencePromptEnd(.touchID, confirmed: false, code: nil) == .cancelled)
    for code: LAError.Code in [
        .userCancel, .appCancel, .systemCancel, .authenticationFailed, .invalidContext,
        .notInteractive, .companionNotAvailable,
    ] {
        #expect(presencePromptEnd(.touchID, confirmed: false, code: code) == .cancelled)
        #expect(presencePromptEnd(.password, confirmed: false, code: code) == .cancelled)
    }
}

@Test func touchIDThatCannotBeUsedFallsToThePassword() {
    for code: LAError.Code in [
        .userFallback, .biometryNotAvailable, .biometryNotEnrolled, .biometryLockout,
        .biometryNotPaired, .biometryDisconnected,
    ] {
        #expect(presencePromptEnd(.touchID, confirmed: false, code: code) == .passwordInstead)
        // The password prompt never falls back further.
        #expect(presencePromptEnd(.password, confirmed: false, code: code) == .cancelled)
    }
    #expect(presencePromptEnd(.touchID, confirmed: false, code: .passcodeNotSet) == .cannotAsk)
    #expect(presencePromptEnd(.password, confirmed: false, code: .passcodeNotSet) == .cannotAsk)
}
