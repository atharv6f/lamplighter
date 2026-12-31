// The sign-in to the owner's ChatGPT plan: the row that opens the browser,
// the box while it is open, and what is said once after the first sign-in.
// The sheet that adds an account draws them all. The set-up says the waiting in
// its own way, and draws the rest.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Continue with ChatGPT", or the box that waits for the browser.
struct PlanSignInRow: View {
    let presses: PlanSignInPresses
    /// Signs in, and does what follows.
    let signIn: () async -> Void
    /// Tells the service of a sign-in it was not told of, and does what
    /// follows.
    let tellNow: () async -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            switch presses.stage {
            case .inBrowser:
                waiting(PlanWords.inBrowser) {
                    TextLink(PlanWords.cancel) { Task { await presses.cancel() } }
                }
            case .checking, .welcome, .added: waiting(AccountAddWords.checking) {}
            case .notTold:
                waiting(PlanWords.notTold) {
                    TextLink(AccountAddWords.checkNow) { Task { await tellNow() } }
                }
            case .ready, .failed, .notUsable:
                SetUpRow(.talk, PlanWords.signIn) { Task { await signIn() } }
                Phrase(PlanWords.agree, .itemDetail)
                PlanFailure(stage: presses.stage)
            }
        }
    }

    private func waiting(_ words: AppWords, @ViewBuilder control: () -> some View) -> some View {
        HStack(spacing: Space.inCard) {
            IconView(.talk, size: .size17).foregroundStyle(Palette.ink2)
            Phrase(words, .itemTitle).frame(maxWidth: .infinity, alignment: .leading)
            control()
        }
        .padding(Space.inCard)
        .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
    }

}

/// Why the last sign-in did not work.
struct PlanFailure: View {
    let stage: PlanSignInStage

    var body: some View {
        switch stage {
        case .failed(let outcome):
            switch outcome.saying {
            case .message(let message)?: RecordTextView(message, role: .note)
            case .words(let words)?: Outcome(.fail, words)
            case nil: Outcome(.fail, PlanWords.failed)
            }
        case .notUsable: Outcome(.fail, PlanWords.failed)
        default: EmptyView()
        }
    }
}

/// Said once, after the first sign-in: that the plan is in use from now on.
struct PlanWelcome: View {
    /// OpenAI's page about how much of the plan is used.
    let usagePage: String?
    let gotIt: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(PlanWords.welcome, .setUpRow)
                Phrase(PlanWords.welcomeNote, .note)
            }
            HStack(spacing: Space.blocks) {
                Button(PlanWords.gotIt.text, action: gotIt)
                    .buttonStyle(.canvas(.ink))
                    .keyboardShortcut(.cancelAction)
                if let usagePage { UsageLink(page: usagePage) }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(Space.cards)
        .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
    }
}

/// "Manage usage".
struct UsageLink: View {
    let page: String
    @State private var notOpened = false
    @Environment(\.webPageOpener) private var opener

    var body: some View {
        // With no opener, as in a picture, the press does nothing.
        OutLink(PlanWords.usage) {
            guard let opener else { return }
            Task { notOpened = await !opener.open(page) }
        }
        if notOpened { Phrase(AccountAddWords.notOpened, .note) }
    }
}

extension ChatViews {
    /// That a chat uses the owner's ChatGPT plan.
    @MainActor static let planInUse = PartViewLine(line: ChatRoutes.planInUse) { context in
        AnyView(PlanInUsePart(context: context))
    }
}

/// Under the message box: "Using ChatGPT plan", and "Manage usage".
private struct PlanInUsePart: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part
    @Environment(\.ground) private var ground

    var body: some View {
        if let part, let page = context.source.planUsagePage(of: part.session) {
            HStack(spacing: Space.blocks) {
                Phrase(PlanWords.using, TextRole.note.on(ground))
                UsageLink(page: page)
            }
            .frame(maxWidth: .infinity)
        }
    }
}

extension ScreenContext {
    /// Where a picture's fixture has the sign-in to a ChatGPT plan.
    var planStage: PlanSignInStage {
        switch local["accounts.plan_stage"] {
        case .string("in_browser"): .inBrowser
        case .string("welcome"): .welcome
        default: .ready
        }
    }
}
