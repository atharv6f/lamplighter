// "What the model was sent at one step": the exact request of one model call
// of a run, part by part in the order it was sent, with what trimming cut
// before it. Each part's text is held as it came, with its source and its
// unseen characters; outside text stays marked.

import Foundation
import LinkRecords
import Words

/// What the page draws.
public struct RecordSentState: Sendable, Equatable {
    /// The run's name, once the run is read.
    public let run: DeveloperRunName?
    /// The model call shown, from 1.
    public let step: Int
    /// The call before, when there is one.
    public let earlier: Int?
    /// The call after, when the run is known to have one.
    public let later: Int?
    /// The request, as its read stands.
    public let request: ReadState<RecordSentRequest>
}

/// The request one model call sent.
public struct RecordSentRequest: Sendable, Equatable {
    /// The model it was sent to.
    public let model: RecordText
    /// The config in use, by its id.
    public let config: RecordText
    /// What was sent, in order.
    public let parts: [RecordSentPart]
    /// The tools offered, as the code names them.
    public let tools: [RecordText]
    /// What was cut from the conversation before this call, one line a cut.
    public let removed: [MarkedText]
}

/// One part of a request.
public struct RecordSentPart: Sendable, Equatable {
    /// What the part is, in plain words.
    public let heading: AppWords
    /// The text, as it came.
    public let text: MarkedText
    /// Whether the provider read it from its cache.
    public let cached: Bool
    /// Whether the part is long fixed text that opens only when asked, so
    /// the page does not show it all over a shoulder.
    public let startsHidden: Bool
}

/// The page, from its two reads: the run, for its name and its count of
/// calls, and the request. The run's count bounds "later"; while the run is
/// not read, only "earlier" is offered.
public func recordSentState(
    step: Int, run: ReadState<RunGetReturns>, sent: ReadState<RecordSentReturns>,
    sessions: [SessionId: Session], now: Date, zone: DrawingZone
) -> RecordSentState {
    let request = sent.developerMapped(recordSentRequest)
    guard case .loaded(let answer) = run else {
        return RecordSentState(
            run: nil, step: step, earlier: earlier(step), later: nil, request: request)
    }
    let steps = answer.run.totals?.steps ?? 0
    return RecordSentState(
        run: developerRunName(
            answer.run, sessions: sessions, now: now, zone: zone),
        step: step, earlier: earlier(step), later: step < steps ? step + 1 : nil,
        request: request)
}

private func earlier(_ step: Int) -> Int? {
    step > 1 ? step - 1 : nil
}

/// The request, from the read's answer.
func recordSentRequest(_ answer: RecordSentReturns) -> RecordSentRequest {
    RecordSentRequest(
        model: RecordText(answer.model, look: .mono),
        config: RecordText(answer.config.rawValue, look: .mono),
        parts: answer.parts.map(recordSentPart),
        tools: answer.tools.map { RecordText($0, look: .mono) }, removed: answer.removed)
}

private func recordSentPart(_ part: SentPart) -> RecordSentPart {
    RecordSentPart(
        heading: recordSentHeading(role: part.role, source: part.text.source), text: part.text,
        cached: part.cached, startsHidden: part.role == "system")
}

/// A part's heading, by its role in the request and who wrote its text.
func recordSentHeading(role: String, source: TextSource) -> AppWords {
    switch role {
    case "system": "System text"
    case "user": userTurnHeading(source)
    case "assistant": "The model's own earlier turn"
    case "tool": "A tool's result"
    default: "A part of a kind this app does not know"
    }
}

/// A part in the owner's turn: the owner's message, or text Lamplighter
/// put in that turn.
private func userTurnHeading(_ source: TextSource) -> AppWords {
    switch source {
    case .you: "Your message"
    case .harness: "Lamplighter's own text, sent in your turn"
    case .outside: "Outside text, sent in your turn"
    default: "Text sent in your turn"
    }
}

/// The run's trace, as the page offers it.
public enum RecordSentTrace: Sendable, Equatable {
    /// The viewer's page for the run: a link once its address passes its
    /// check against the trace port.
    case link(TraceLinkState)
    /// Why there is none now, in the service's words.
    case none(MarkedText)
}

/// The run's trace, once both the trace's read and the settings are in.
/// Until then, or when either could not be read, the page offers nothing.
public func recordSentTrace(
    _ trace: ReadState<RecordTraceReturns>, settings: ReadState<SettingsGetReturns>
) -> RecordSentTrace? {
    guard case .loaded(let found) = trace, case .loaded(let set) = settings else { return nil }
    if let address = found.address {
        return .link(TraceLinkState(address: address, tracePort: set.settings.tracePort))
    }
    return found.whyNot.map(RecordSentTrace.none)
}
