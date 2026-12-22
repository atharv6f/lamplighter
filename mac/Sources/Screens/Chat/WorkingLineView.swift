// What a chat shows under a run at work: the reply as the model writes it,
// then a turning star, an emoji line for the kind of work, and how long the
// run has worked. A held run says what it waits for instead. Everything moves on the app's own clock, so a picture of
// the page, taken at a set time, always looks the same.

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
            } else {
                WorkingLineView(working: working, now: context.now)
            }
        }
    }
}

/// In the working line's place while the run is held: what it waits for, why,
/// and the way to the switch that lets it go on.
private struct HeldRunView: View {
    let held: HeldRun
    let context: ScreenContext

    var body: some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            IconView(.held).foregroundStyle(Palette.ink)
                .frame(width: StepLayout.iconWidth)
                .padding(.top, Space.related)
            VStack(alignment: .leading, spacing: Space.inControl) {
                HStack(spacing: Space.inControl) {
                    Phrase(ChatWords.heldAt, .chatStepNow).layoutPriority(1)
                    StepLineView(line: StepLine(lead: held.wants, target: held.target))
                }
                .frame(minHeight: StepLayout.lineHeight)
                Phrase(ChatWords.heldUntil, .chatDetailText)
                if context.opens(.keepHere) {
                    TextLink(KeepHereWords.title, icon: .lock) {
                        context.navigation.open(.keepHere)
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
            // Plain until the reply is saved, which then takes its place
            // drawn with its headings, lists and code.
            MarkedTextView(
                live.text, role: TextRole.chatReply.on(ground),
                outsideLabel: ShellWords.fromOutside)
        }
    }
}

/// The turning star, the emoji line and the time worked, drawn again eight
/// times a second.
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
