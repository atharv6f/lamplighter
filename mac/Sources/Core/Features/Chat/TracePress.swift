// A press that opens a run's trace, or one call in it, in Phoenix. The
// service is asked at the press and not before: it looks in Phoenix first,
// which can take two seconds, and what it finds can change by the minute.

import LinkRecords
import Observation
import Ports
import Words

/// What a press opens in Phoenix.
public enum TracePlace: Sendable, Equatable {
    /// The whole run.
    case run
    /// One model call of it, counted from 1.
    case modelCall(Int)
    /// One tool call of it.
    case toolCall(ItemId)
}

/// Why a press opened nothing.
public enum TraceProblem: Sendable, Equatable {
    /// The service says there is no such page now, and why.
    case said(MarkedText)
    /// The app's own words, when the service gave none.
    case words(AppWords)
}

/// The presses of one run's details that open Phoenix.
@MainActor @Observable public final class TracePress {
    /// Whether a press is on its way. Another one waits for it.
    public private(set) var opening = false
    /// Why the last press opened nothing, or nil when it did.
    public private(set) var problem: TraceProblem?

    /// No press yet.
    public init() {}

    /// Asks the service for the place's page and hands it to the browser,
    /// once its address passes the check against the trace port.
    public func open(
        _ place: TracePlace, of run: RunId, port: Int, client: LinkClient, opener: any Opener
    ) async {
        guard !opening else { return }
        opening = true
        problem = nil
        problem = await tried(place, of: run, port: port, client: client, opener: opener)
        opening = false
    }

    private func tried(
        _ place: TracePlace, of run: RunId, port: Int, client: LinkClient, opener: any Opener
    ) async -> TraceProblem? {
        switch await client.read(Calls.recordTrace, traceParams(place, of: run), apply: { _ in }) {
        case .answered(let answer):
            guard let address = answer.address else {
                return answer.whyNot.map(TraceProblem.said) ?? .words(TracePressWords.noAnswer)
            }
            let link = TraceLinkState(address: address, tracePort: port)
            return await link.opened(by: opener) ? nil : .words(TracePressWords.notOpened)
        case .refused(let error):
            return .said(error.message)
        case .noAnswer, .notDecoded, .notLinked:
            return .words(TracePressWords.noAnswer)
        }
    }
}

private func traceParams(_ place: TracePlace, of run: RunId) -> RecordTraceParams {
    switch place {
    case .run: RecordTraceParams(run: run)
    case .modelCall(let number): RecordTraceParams(run: run, step: number)
    case .toolCall(let item): RecordTraceParams(run: run, item: item)
    }
}

/// The words of the way into Phoenix.
public enum TracePressWords {
    /// Opens the whole run.
    public static let open: AppWords = "Open in Phoenix"
    /// While the service looks for the page.
    public static let opening: AppWords = "Opening…"
    static let noAnswer: AppWords = "Couldn't get the trace. Try again in a moment."
    static let notOpened: AppWords = "Couldn't open Phoenix in your browser."
}
