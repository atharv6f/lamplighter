// What a chat shows under a run at work: the reply as the model writes it,
// then a turning star, an emoji line for the kind of work, how long the run
// has worked and what it has cost. A held run says what it waits for
// instead. Everything moves on the app's own clock, so a picture of the
// page, taken at a set time, always looks the same.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The reply being written, then the working line.
struct WorkingView: View {
    let working: WorkingNow
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if working.showsText, let live = context.source.store.writing.text(of: working.session)
            {
                LiveTextView(live: live)
            }
            if let held = working.held {
                HeldRunView(held: held, context: context)
            } else if !working.signIns.isEmpty {
                SignInWaitView(accounts: working.signIns, context: context)
            } else {
                WorkingLineView(working: working, now: context.now)
            }
        }
    }
}

/// In the working line's place while the run is held: the step it waits at,
/// why, and the way to the switch that lets it go on.
private struct HeldRunView: View {
    let held: StepLine
    let context: ScreenContext

    var body: some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            IconView(.onHold).foregroundStyle(Palette.ink)
                .frame(width: StepLayout.iconWidth)
                .padding(.top, Space.related)
            VStack(alignment: .leading, spacing: Space.inControl) {
                StepLineView(line: held).frame(minHeight: StepLayout.lineHeight)
                Phrase(ChatWords.onHoldWhy, .chatQuiet)
                if context.opens(.keepHere) {
                    TextLink(ChatWords.changeKeepHere) { context.navigation.open(.keepHere) }
                }
            }
        }
    }
}

/// In the working line's place while the run waits for a sign-in: what it
/// waits for, and the way to each account's page.
private struct SignInWaitView: View {
    let accounts: [SignInAwaited]
    let context: ScreenContext

    var body: some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            IconView(.onHold).foregroundStyle(Palette.ink)
                .frame(width: StepLayout.iconWidth)
                .padding(.top, Space.related)
            VStack(alignment: .leading, spacing: Space.inControl) {
                ForEach(accounts, id: \.server) { account in
                    JobsLineView(account.line, role: .chatStep)
                        .frame(minHeight: StepLayout.lineHeight)
                    if context.opens(.connector(server: account.server)) {
                        TextLink(ChatWords.signIn) {
                            context.navigation.open(.connector(server: account.server))
                        }
                    }
                }
            }
        }
    }
}

/// The model's words so far. Only this view reads the text, so a new piece
/// draws this view again and not the whole page.
private struct LiveTextView: View {
    let live: LiveText
    @Environment(\.ground) private var ground

    var body: some View {
        if !live.text.text.isEmpty {
            // In its forms from its first words, as the saved reply that
            // takes its place is drawn, so the page does not jump when a table
            // or a heading would turn up only at the end.
            MarkedTextView(
                reply: live.text, blocks: formattedReply(live.text),
                roles: ReplyRoles.chatReply.on(ground), outsideLabel: ShellWords.fromOutside)
        }
    }
}

/// The turning star, the emoji line, the time worked and the cost, drawn
/// again eight times a second.
private struct WorkingLineView: View {
    let working: WorkingNow
    let now: @MainActor () -> Date
    @Environment(\.ground) private var ground
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        TimelineView(.periodic(from: .distantPast, by: 0.125)) { _ in
            let elapsed = now().timeIntervalSince(working.since.date)
            let seconds = Int(elapsed.rounded(.down))
            HStack(spacing: Space.blocks) {
                Text(verbatim: star(elapsed))
                    .role(TextRole.workingStar.on(ground))
                    .frame(width: StepLayout.iconWidth)
                    .accessibilityHidden(true)
                Phrase(
                    WorkingWords.line(working.theme, run: working.run.rawValue, second: seconds)
                        + "…",
                    TextRole.chatStepNow.on(ground))
                Phrase(WorkingWords.elapsed(seconds: seconds), TextRole.chatStepAside.on(ground))
                    .monospacedDigit()
                if let spent = working.spent {
                    Phrase(moneyWords(spent), TextRole.chatStepAside.on(ground))
                        .monospacedDigit()
                }
            }
            .frame(minHeight: StepLayout.lineHeight)
            .accessibilityElement(children: .combine)
        }
    }

    /// The star's shape now: it grows and shrinks through six shapes, eight
    /// a second, and stands still where motion is reduced.
    private func star(_ elapsed: TimeInterval) -> String {
        guard !reduceMotion else { return "✻" }
        let shapes = ["·", "✢", "✳", "✶", "✻", "✽", "✻", "✶", "✳", "✢"]
        let frame = Int((max(elapsed, 0) * 8).rounded(.down))
        return shapes[frame % shapes.count]
    }
}

extension TextRole {
    /// The turning star beside the line of a run at work.
    static let workingStar = TextRole(.body, Palette.teal)
}
