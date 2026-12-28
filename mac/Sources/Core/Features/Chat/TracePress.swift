// A press that opens a whole chat, a run or one call in it in Phoenix. The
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

/// The presses of one screen that open Phoenix.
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
        await press(port: port, opener: opener) {
            let params = traceParams(place, of: run)
            return page(of: await client.read(Calls.recordTrace, params, apply: { _ in })) {
                Page(address: $0.address, whyNot: $0.whyNot)
            }
        }
    }

    /// Asks the service for the page of a whole chat, or of one run of a
    /// job, and hands it to the browser after the same check.
    public func open(
        chat: SessionId, port: Int, client: LinkClient, opener: any Opener
    ) async {
        await press(port: port, opener: opener) {
            let params = SessionTraceParams(session: chat)
            return page(of: await client.read(Calls.sessionTrace, params, apply: { _ in })) {
                Page(address: $0.address, whyNot: $0.whyNot)
            }
        }
    }

    private func press(
        port: Int, opener: any Opener, asking: () async -> Result<Page, NoPage>
    ) async {
        guard !opening else { return }
        opening = true
        problem = nil
        switch await asking() {
        case .success(let page): problem = await followed(page, port: port, opener: opener)
        case .failure(let none): problem = none.problem
        }
        opening = false
    }

    private func followed(_ page: Page, port: Int, opener: any Opener) async -> TraceProblem? {
        guard let address = page.address else {
            return page.whyNot.map(TraceProblem.said) ?? .words(TracePressWords.noAnswer)
        }
        let link = TraceLinkState(address: address, tracePort: port)
        return await link.opened(by: opener) ? nil : .words(TracePressWords.notOpened)
    }
}

/// What the service said of a page: its address, or why there is none.
private struct Page {
    let address: String?
    let whyNot: MarkedText?
}

/// Why the service gave no answer about a page.
private struct NoPage: Error {
    let problem: TraceProblem
}

private func page<Returns>(
    of answer: CallAnswer<Returns>, read: (Returns) -> Page
) -> Result<Page, NoPage> {
    switch answer {
    case .answered(let returned): .success(read(returned))
    case .refused(let error): .failure(NoPage(problem: .said(error.message)))
    case .noAnswer, .notDecoded, .notLinked:
        .failure(NoPage(problem: .words(TracePressWords.noAnswer)))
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
