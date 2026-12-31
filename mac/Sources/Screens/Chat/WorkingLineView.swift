// What a chat shows under a run at work: what the model thinks and the reply,
// each as it comes, then a turning star, an emoji line for the kind of work, how long the run
// has worked and what it has cost. A held run says what it waits for
// instead. Everything moves on the app's own clock, so a picture of the
// page, taken at a set time, always looks the same.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What the model thinks and the reply being written, then the working line.
struct WorkingView: View {
    let working: WorkingNow
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if working.showsThinking,
                let thought = context.source.store.thinking.thought(of: working.session)
            {
                // Another call thinks anew, so what was opened of this one closes.
                LiveThoughtView(live: thought)
                    .id(context.source.store.thinking.calls[working.session]?.step)
            }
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
        words.task(id: live.text) {
            guard live.beginRest() else { return }
            // Also when the view goes, so that another one starts afresh.
            try? await Task.sleep(for: .milliseconds(200))
            live.endRest()
        }
    }

    @ViewBuilder private var words: some View {
        if !live.text.text.isEmpty {
            // In its forms from its first words, as the saved reply that
            // takes its place is drawn, so the page does not jump when a table
            // or a heading would turn up only at the end.
            if live.forms.isFormatted {
                GrowingReply(forms: live.forms)
            } else {
                MarkedTextView(
                    live.text, role: TextRole.chatReply.on(ground),
                    outsideLabel: ShellWords.fromOutside)
            }
        }
    }
}

/// A growing reply in its forms. What no longer changes is drawn once, and a
/// new piece draws only the end again, so a long reply is as quick to go on
/// with as a short one.
struct GrowingReply: View {
    let forms: GrowingForms

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            ForEach(forms.settled) { stretch in
                ReplyStretch(
                    blocks: stretch.blocks,
                    above: stretch.id > 0 ? forms.settled[stretch.id - 1].blocks.last : nil
                )
                .equatable()
            }
            if !forms.tail.isEmpty {
                ReplyStretch(blocks: forms.tail, above: forms.settled.last?.blocks.last)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Some of a reply's blocks, under the block they follow.
private struct ReplyStretch: View, Equatable {
    let blocks: [TextBlock]
    let above: TextBlock?
    @Environment(\.ground) private var ground

    nonisolated static func == (left: ReplyStretch, right: ReplyStretch) -> Bool {
        left.blocks == right.blocks && left.above == right.above
    }

    var body: some View {
        FormattedReply(blocks: blocks, roles: ReplyRoles.chatReply.on(ground))
            .padding(.top, startsUnderWords ? Space.related : 0)
    }

    /// Whether they start with a heading under running text. The whole reply,
    /// drawn as one, leaves more room there.
    private var startsUnderWords: Bool {
        guard case .heading? = blocks.first else { return false }
        switch above {
        case .code?, .table?, nil: return false
        default: return true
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
