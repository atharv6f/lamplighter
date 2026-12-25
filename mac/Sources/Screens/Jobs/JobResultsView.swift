// A job's results on its page: one on a white sheet, with when it ran, what
// it said it found and its reply as written. The arrows go a result back or
// on, and the date opens the list of them. A question the job waits with is
// answered here, and a failed run shows what it tried.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The job's results, or where their read stands.
struct JobResultsView: View {
    let results: JobResultsList
    let context: ScreenContext
    let job: JobId
    /// The parts the gate let in on this page, the question card's bodies
    /// among them.
    let plugged: [PartLine]
    /// The result picked, by its time's key, or nil for the newest.
    @Binding var picked: OccurrenceKey?
    let readMore: () -> Void
    let tryAgain: () -> Void
    @State private var listed = false

    var body: some View {
        switch results {
        case .loading:
            EmptyView()
        case .failed(let failure):
            JobsReadFailedView(failure, tryAgain: tryAgain)
        case .loaded(let results, let quietSince, let more):
            let shown = self.results.shown(picked)?.key
            let at = results.firstIndex { $0.key == shown } ?? 0
            VStack(alignment: .leading, spacing: Space.blocks) {
                if let quietSince { Phrase(quietSince, .note) }
                if results.indices.contains(at) {
                    sheet(results, at: at, more: more)
                } else {
                    Phrase(JobsWords.noRunsYet, .itemDetail)
                    JobsMoreView(more: more, readMore: readMore)
                }
            }
        }
    }

    private func sheet(_ results: [JobResult], at: Int, more: MorePages) -> some View {
        let result = results[at]
        return VStack(alignment: .leading, spacing: Space.cards) {
            HStack(spacing: Space.inControl) {
                step(JobsWords.resultBefore, .back, to: at + 1, of: results, more: more)
                Button {
                    listed.toggle()
                } label: {
                    HStack(spacing: Space.inControl) {
                        Phrase(result.when, .jobsResultWhen)
                        IconView(.down, size: .size13).foregroundStyle(Palette.ink3)
                    }
                }
                .buttonStyle(.press(.link))
                .accessibilityHint(Text(verbatim: JobsWords.allResults.text))
                step(JobsWords.resultAfter, .chev, to: at - 1, of: results, more: more)
                Spacer(minLength: 0)
                if let outcome = result.outcome { JobsOutcomeView(outcome) }
            }
            // The arrow has room to press around it, so the row starts that
            // much further left for the arrow to stand over the result's edge.
            .padding(.leading, -Space.related)
            if listed { list(results, at: at, more: more) }
            JobResultBody(context: context, job: job, result: result, plugged: plugged)
                // Another result's card or reply starts anew.
                .id(result.key)
        }
        .onWhiteSheet()
    }

    /// An arrow to the result before or after. Past the oldest one read it
    /// reads more, and is off once there are none.
    private func step(
        _ words: AppWords, _ icon: Icon, to next: Int, of results: [JobResult], more: MorePages
    ) -> some View {
        IconButton(icon, words) {
            if results.indices.contains(next) { picked = results[next].key } else { readMore() }
        }
        .disabled(!results.indices.contains(next) && (next < 0 || more == .end))
    }

    private func list(_ results: [JobResult], at: Int, more: MorePages) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(results, id: \.key) { result in
                Button {
                    picked = result.key
                    listed = false
                } label: {
                    HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
                        JobsDotView(dot: result.dot)
                        When(result.when, width: 96)
                        JobsLineView(result.line, role: .jobsSaid)
                            .lineLimit(1).truncationMode(.tail)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .padding(Space.related)
                    .background(
                        RoundedRectangle(cornerRadius: Radius.small)
                            .fill(result.key == results[at].key ? Palette.fill : Palette.bg)
                    )
                    .contentShape(Rectangle())
                }
                .buttonStyle(.press(.row))
            }
            JobsMoreView(more: more, readMore: readMore).padding(Space.related)
        }
    }
}

/// What one result came to.
private struct JobResultBody: View {
    let context: ScreenContext
    let job: JobId
    let result: JobResult
    let plugged: [PartLine]
    @State private var asks = QuestionAsks()

    /// Whether the service gives the chats that replies are read from.
    private var givesChats: Bool {
        context.source.store.facts?.offers(Calls.sessionTimeline.row.capability) == true
    }

    var body: some View {
        switch result.shows {
        case .reply(let place, let headline):
            if let headline { RecordTextView(headline, role: .jobsResultTitle) }
            if givesChats {
                JobReplyView(context: context, place: place)
                JobChatLink(context: context, session: place.session)
            } else if headline == nil {
                JobsLineView(result.line, role: .jobsSaid)
            }
        case .failed(let occurrence, let session):
            if givesChats {
                JobFailedView(
                    context: context, job: job, occurrence: occurrence, session: session)
            } else {
                JobsLineView(result.line, role: .jobsSaid)
            }
        case .asks(let session):
            if let question = context.source.store.openQuestions.values.first(where: {
                $0.job?.job == job
            }) {
                QuestionAsk(question: question, asks: asks, plugged: plugged, context: context)
            } else {
                Phrase(JobsWords.waits, .jobsSaid)
            }
            if let session { JobChatLink(context: context, session: session) }
        case .words(let words):
            Phrase(words, .jobsSaid)
        }
    }
}

/// The reply of one run, read from its chat.
struct JobReplyView: View {
    let context: ScreenContext
    let place: JobReplyPlace

    private var timeline: SessionTimelineParams { SessionTimelineParams(session: place.session) }

    var body: some View {
        let loader = context.source.loader
        // A stack holds the read, since a reply still loading is no view.
        VStack(alignment: .leading, spacing: Space.cards) {
            switch loader.state(Calls.sessionTimeline, timeline) {
            case .notAsked, .loading:
                EmptyView()
            case .failed(let failure):
                JobsReadFailedView(failure) {
                    Task { await loader.tryAgain(Calls.sessionTimeline, timeline) }
                }
            case .loaded(let answer):
                if let reply = jobReply(answer.items, run: place.run) {
                    WrittenText(
                        reply, roles: .written(body: .jobsReply),
                        outsideLabel: JobsWords.fromOutside)
                } else {
                    Phrase(JobsWords.noReplyHere, .jobsSaid)
                }
            }
        }
        .holdingRead(Calls.sessionTimeline, timeline, in: loader)
    }
}

/// The way to the run's chat, with its steps and where the owner can answer.
struct JobChatLink: View {
    let context: ScreenContext
    let session: SessionId

    var body: some View {
        if context.opens(.chat(session)) {
            TextLink(JobsWords.openItsChat) { context.navigation.open(.chat(session)) }
        }
    }
}
