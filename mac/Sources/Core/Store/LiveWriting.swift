// The reply the model is writing in each session, as the `writing` signal
// tells it. Nothing here is saved by the service: the run's step items and
// its reply item take its place once they arrive.
//
// The call and the text are held apart so that a chat page, which is made
// again whenever what it reads changes, reads only the call, which changes
// once per model call. Only the view of the text itself reads the text,
// which changes with every piece the model writes.

import LinkRecords
import Observation

/// A model call writing a reply now.
public struct WritingCall: Sendable, Equatable {
    /// Its run.
    public let run: RunId
    /// The model call, counted as a step item's `step` is.
    public let step: Int
}

/// What one session's model has written so far in its newest call.
@MainActor @Observable public final class LiveText {
    /// The whole text so far, empty while the model thinks.
    public private(set) var text: MarkedText
    /// The text in its forms. Not watched by itself: it changes with the text.
    @ObservationIgnored public private(set) var forms = GrowingForms()

    /// The newest text told while the view rested. Nil when it did not, or
    /// none came.
    @ObservationIgnored private var kept: MarkedText?
    @ObservationIgnored private var isResting = false

    init(_ text: MarkedText) {
        self.text = text
        forms.take(text)
    }

    func take(_ text: MarkedText) {
        guard !isResting || !Self.isLong(text) else { return kept = text }
        show(text)
    }

    /// The view drew the text, and draws no more of it until `endRest`. A
    /// piece of a very long text takes long to draw, and a model can write
    /// faster than that: the window would have time for nothing else. False
    /// for a text that is quick to draw, which needs no rest.
    public func beginRest() -> Bool {
        isResting = Self.isLong(text)
        return isResting
    }

    /// The rest is over: what came meanwhile is shown at once.
    public func endRest() {
        isResting = false
        if let kept { show(kept) }
    }

    private func show(_ text: MarkedText) {
        kept = nil
        forms.take(text)
        self.text = text
    }

    private static func isLong(_ text: MarkedText) -> Bool {
        text.text.utf8.count > Limits.quicklyDrawnBytes
    }
}

/// The replies being written, by session.
@MainActor @Observable public final class LiveWriting {
    /// The call each session's model is writing in, as last told.
    public private(set) var calls: [SessionId: WritingCall] = [:]
    @ObservationIgnored private var texts: [SessionId: LiveText] = [:]

    /// Makes an empty holder.
    public init() {}

    /// The text a session's model has written so far, when one was told.
    public func text(of session: SessionId) -> LiveText? {
        texts[session]
    }

    /// Takes one signal. Each carries the whole text, so it replaces what is
    /// held. A value is set only when it differs, so the views that read it
    /// are made again only then.
    func apply(_ told: WritingSignal) {
        let call = WritingCall(run: told.run, step: told.step)
        if calls[told.session] != call {
            calls[told.session] = call
        }
        // As the saved reply that takes its place is shown.
        let text = asChatText(told.text)
        guard let held = texts[told.session] else {
            texts[told.session] = LiveText(text)
            return
        }
        if held.text != text {
            held.take(text)
        }
    }

    /// Forgets everything, as a start-over does.
    func dropEverything() {
        calls = [:]
        texts = [:]
    }
}
