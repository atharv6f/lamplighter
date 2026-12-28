// Setting up a job from the home page: "Set up a job" among the starts under
// the composer chooses it, as "New job" on the jobs page does. While it is
// chosen the home page's centre is this one: what to say, a composer whose
// first message asks the agent for the job, and the way to a form instead.
// The agent proposes the job with its check on a card, and nothing runs
// until the owner's yes there.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Set up a job", among the home page's starts.
struct JobsSetUpStart: View {
    @Environment(\.homeStartState) private var start

    static let line = PartViewLine(line: JobsRoutes.setUpStartPart) { _ in
        AnyView(JobsSetUpStart())
    }

    var body: some View {
        if let start {
            Button(JobsHomeWords.setUpAJob.text) { start.choose(JobsRoutes.setUpStart) }
                .buttonStyle(.canvas(.line, height: .small))
        }
    }
}

/// The home page's centre while a job is being set up.
struct JobsSetUpCentre: View {
    let context: ScreenContext
    @Environment(\.homeStartState) private var start

    static let line = PartViewLine(line: JobsRoutes.setUpCentrePart) { context in
        AnyView(JobsSetUpCentre(context: context))
    }

    var body: some View {
        if let start, start.chosen == JobsRoutes.setUpStart {
            JobsSetUpComposer(start: start, context: context)
        }
    }
}

/// The title, the composer, and the links of the start that sets up a job.
private struct JobsSetUpComposer: View {
    @Bindable var start: HomeStart
    let context: ScreenContext

    var body: some View {
        VStack(spacing: Space.inCard) {
            PageTitle(JobsHomeWords.setUpAJob)
                .accessibilityAddTraits(.isHeader)
            Phrase(JobsHomeWords.lead, .lead)
                .multilineTextAlignment(.center)
        }
        Composer(
            JobsHomeWords.message, prompt: JobsHomeWords.prompt, text: $start.draft,
            onReturn: send,
            added: { DraftLinksRow(links: start.links, loader: context.source.loader) },
            note: {
                SentOutLine(line: context.source.loader.sendsOut(start))
                LinksTooManyLine(links: start.links)
            },
            controls: { EmptyView() },
            send: {
                SendButton(.send, JobsHomeWords.send, tip: ActWords.sendTip, action: send)
                    .disabled(!start.hasMessage || start.control?.state == .sending)
            }
        )
        .disabled(start.control == nil)
        HStack(spacing: Space.inCard) {
            if context.opens(.jobForm(draft: nil)) {
                TextLink(JobsHomeWords.formInstead) {
                    context.navigation.open(.jobForm(draft: nil))
                }
            }
            TextLink(JobsHomeWords.plainChat) { start.choose(nil) }
        }
        if let control = start.control {
            StartAfter(start: start, control: control, context: context)
        }
    }

    private func send() {
        let sendOut = context.source.loader.sendsOut(start) != nil
        Task { await start.send(sendOut: sendOut) }
    }
}

/// The words of setting up a job from the home page.
enum JobsHomeWords {
    static let setUpAJob: AppWords = "Set up a job"
    static let lead: AppWords =
        "Say what it should do and when. Lamplighter proposes the job with its check, and nothing runs until you confirm."
    static let message: AppWords = "What the job should do"
    static let prompt: AppWords =
        "Every evening at 9, read my notes folder and tell me what I left open."
    static let send: AppWords = "Send"
    static let formInstead: AppWords = "Fill in a form instead"
    static let plainChat: AppWords = "A plain chat instead"
}
