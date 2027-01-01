// What the model of each session thinks now, as the `thinking` signal tells
// it. Nothing here is saved by the service in this form: once the call is
// over, its step holds what the model thought.
//
// The call and the text are held apart for the reason `LiveWriting` gives:
// a chat page reads only the call.

import LinkRecords
import Observation
import Words

/// What one session's model thinks, or last thought.
@MainActor @Observable public final class LiveThought {
    /// All that is held of it now.
    public private(set) var thinking: ThoughtSoFar

    init(_ thinking: ThoughtSoFar) {
        self.thinking = thinking
    }

    func take(_ thinking: ThoughtSoFar) {
        self.thinking = thinking
    }
}

/// What the models think, by session.
@MainActor @Observable public final class LiveThinking {
    /// The call each session's model thinks in, as last told.
    public private(set) var calls: [SessionId: WritingCall] = [:]
    @ObservationIgnored private var thoughts: [SessionId: LiveThought] = [:]

    /// Makes an empty holder.
    public init() {}

    /// What a session's model thinks, when it was told.
    public func thought(of session: SessionId) -> LiveThought? {
        thoughts[session]
    }

    /// Takes one signal, which replaces what is held.
    func apply(_ told: ThinkingSignal) {
        let thinking = asChatThought(told.thinking)
        if let held = thoughts[told.session] {
            held.take(thinking)
        } else {
            thoughts[told.session] = LiveThought(thinking)
        }
        let call = WritingCall(run: told.run, step: told.step)
        if calls[told.session] != call {
            calls[told.session] = call
        }
    }

    /// Forgets everything, as a start-over does.
    func dropEverything() {
        calls = [:]
        thoughts = [:]
    }
}

extension ThoughtSoFar {
    /// "Thinking" while it goes on, then "Thought for 4 s".
    public var words: AppWords {
        guard let until else { return WorkWords.thinking }
        return WorkWords.thought(seconds: until.date.timeIntervalSince(since.date))
    }
}

/// The thought as a chat shows a text.
private func asChatThought(_ thinking: ThoughtSoFar) -> ThoughtSoFar {
    ThoughtSoFar(text: asChatText(thinking.text), since: thinking.since, until: thinking.until)
}

/// The work on a comment, its thought as a chat shows a text.
func asChatWork(_ work: CommentWork) -> CommentWork {
    CommentWork(
        since: work.since, thinking: work.thinking.map(asChatThought), steps: work.steps)
}
