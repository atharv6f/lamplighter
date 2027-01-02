// The yeses that wait a few seconds before they are sent. Something that can't
// be taken back, such as an email, goes out only after its Undo has been in
// view for that long, since a press is quicker than reading. While it waits
// nothing has left the app: if the app closes, the question is still open.

import LinkRecords
import Observation
import Ports
import Words

/// One yes that waits, or one that waited and was not sent.
public struct HeldSend: Sendable, Equatable, Identifiable {
    /// The question it answers.
    public let id: QuestionId
    /// What happens at the end of the wait: "Sending", "Sending 3 emails". For a no
    /// it is "Not sent".
    public let words: AppWords
    /// Who it goes to, when it is one. The name is not the app's own words.
    public let to: MarkedText?
    /// That it was not sent, or may not have been. Nil while it waits.
    public internal(set) var notSent: AppWords?
}

/// The yeses of one source that wait.
@MainActor @Observable public final class HeldSends {
    /// Those that wait and those that were not sent, the oldest first.
    public private(set) var all: [HeldSend] = []

    @ObservationIgnored private var waits: [QuestionId: OnceSignal] = [:]
    @ObservationIgnored private var stopped: Set<QuestionId> = []
    @ObservationIgnored private let clock: any Clock

    init(clock: any Clock) {
        self.clock = clock
    }

    /// Whether any yes waits now.
    public var isWaiting: Bool {
        all.contains { $0.notSent == nil }
    }

    /// The owner pressed Undo on one. Its question stays open.
    public func undo(_ question: QuestionId) {
        stop(question)
        all.removeAll { $0.id == question }
    }

    /// The owner has read why one was not sent.
    public func seen(_ question: QuestionId) {
        all.removeAll { $0.id == question && $0.notSent != nil }
    }

    /// The no of a question waited out its seconds. Its card says what came of it.
    func forget(_ question: QuestionId) {
        all.removeAll { $0.id == question }
    }

    /// Nobody can press Undo from here on, as when the Mac goes to sleep or
    /// the window closes, so none that waits is sent, and each says so.
    public func stopAll() {
        for one in all where one.notSent == nil { stop(one.id) }
    }

    /// Waits out the few seconds of one yes. False when it is not to be sent.
    func wait(for question: QuestionId, words: AppWords, to: MarkedText?) async -> Bool {
        all.removeAll { $0.id == question }
        all.append(HeldSend(id: question, words: words, to: to))
        stopped.remove(question)
        let over = OnceSignal()
        waits[question] = over
        let began = clock.elapsed()
        let counting = Task { [clock] in
            if await clock.wait(seconds: Limits.sendWaitsSeconds) { over.fire() }
        }
        await over.wait()
        counting.cancel()
        waits[question] = nil
        let isLate = clock.elapsed() - began > Limits.sendTooLateSeconds
        return stopped.remove(question) == nil && !isLate && !Task.isCancelled
    }

    /// The act of a yes that waited came this far. One that did not go out,
    /// for a reason other than the owner's Undo, stays in view and says so.
    func ended(_ question: QuestionId, _ state: ActState) {
        guard let place = all.firstIndex(where: { $0.id == question }) else { return }
        switch state {
        case .done: all.remove(at: place)
        case .notConfirmed: all[place].notSent = HeldWords.notKnown
        case .refused(let refusal) where refusal.shows == .notKnownWhetherDone:
            all[place].notSent = HeldWords.notKnown
        case .ended(.recordChanged):
            all[place].notSent = HeldWords.changed
        case .refused(let refusal) where refusal.refusal?.reason == "not_open":
            all[place].notSent = HeldWords.changed
        default: all[place].notSent = HeldWords.notSent
        }
    }

    private func stop(_ question: QuestionId) {
        stopped.insert(question)
        waits[question]?.fire()
    }
}

/// The words of a yes that waits.
public enum HeldWords {
    /// The control that takes it back.
    public static let undo: AppWords = "Undo"
    /// The control that puts the line away.
    public static let close: AppWords = "OK"
    /// Between what is sent and who gets it.
    public static let to: AppWords = "to"
    /// It waited and was not sent.
    public static let notSent: AppWords = "Not sent"
    /// The question changed, or was answered somewhere else. What that answer
    /// did is not known here, so this does not say that nothing went out.
    public static let changed: AppWords = "Not sent. The request changed."
    /// No answer came to the yes.
    public static let notKnown: AppWords = "No answer came. It may have been sent."
}
