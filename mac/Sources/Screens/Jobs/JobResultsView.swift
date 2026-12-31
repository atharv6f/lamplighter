// What a job came to, as its page shows it: when it ran and how that went, what
// it said it found, and its reply as written. A failed run shows what it tried.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The result the page shows, or where the read of the results stands. Nothing
/// for a job that has none yet, whose title says so.
struct JobResultView: View {
    let results: JobResultsList
    /// The result picked, by its time's key, or nil for the newest.
    let picked: OccurrenceKey?
    /// The page's title, once it is known.
    let title: JobsLine?
    let job: JobId
    let context: ScreenContext
    let tryAgain: () -> Void

    var body: some View {
        if case .failed(let failure) = results {
            JobsReadFailedView(failure, tryAgain: tryAgain)
        } else if let result = results.shown(picked) {
            VStack(alignment: .leading, spacing: Space.inCard) {
                HStack(spacing: Space.blocks) {
                    Phrase(result.when, .note)
                    if let outcome = result.outcome { JobsOutcomeView(outcome) }
                }
                JobResultBody(context: context, job: job, result: result, title: title)
            }
            // Another result's card or reply starts anew.
            .id(result.key)
        }
    }
}

/// What one result came to.
private struct JobResultBody: View {
    let context: ScreenContext
    let job: JobId
    let result: JobResult
    /// The page's title, which the newest result's own words often are.
    let title: JobsLine?

    /// Whether the service gives the chats that replies are read from.
    private var givesChats: Bool {
        context.source.store.facts?.offers(Calls.sessionTimeline.row.capability) == true
    }

    var body: some View {
        switch result.shows {
        case .reply(let place, let headline):
            if let headline, JobsLine([.record(headline)]) != title {
                RecordTextView(headline, role: .jobsResultTitle)
            }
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
            // The card that takes the answer is at the top of the page.
            Phrase(JobsWords.waits, .jobsSaid)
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

    var body: some View {
        let loader = context.source.loader
        // A stack holds the read, since a reply still loading is no view.
        VStack(alignment: .leading, spacing: Space.cards) {
            switch loader.chatSoFar(place.session) {
            case .notAsked, .loading:
                EmptyView()
            case .failed(let failure):
                JobsReadFailedView(failure) {
                    Task { await loader.readChatAgain(place.session) }
                }
            case .loaded(let chat):
                if let reply = jobReply(chat.items, run: place.run) {
                    WrittenText(
                        reply, roles: .written(body: .jobsReply),
                        outsideLabel: JobsWords.fromOutside)
                } else {
                    Phrase(JobsWords.noReplyHere, .jobsSaid)
                }
            }
        }
        .holdingChat(place.session, in: loader)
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
