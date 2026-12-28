// What a page says of the thing that needs the owner there: its card, with
// what it needs and the presses that see to it, or, once it was put off, when
// it comes up again. A question for a yes and one with ready answers have
// cards of their own, which take "Later" from here.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension EnvironmentValues {
    /// The presses of the page a thing that needs the owner is drawn on. Nil
    /// on a page that lets nothing be put off.
    @Entry var needsYouPresses: NeedsYouPresses? = nil
}

/// The card of what needs the owner here, or the line of what they put off.
struct NeedsYouHereView: View {
    let place: NeedsYouPlace
    let context: ScreenContext

    var body: some View {
        let store = context.source.store
        switch needsYouHere(place, store: store, now: context.now()) {
        case .waits(let entry):
            if let card = needsYouCard(entry, store: store) {
                NeedsYouCardView(card: card, entry: entry, context: context)
            } else if entry.kind == .connect, let app = entry.app, let job = entry.job {
                JobConnectCard(app: app, job: job, entry: entry, context: context).id(entry.id)
            } else if entry.kind == .jobOver, let job = entry.job {
                JobOverCard(job: job, entry: entry, context: context).id(entry.id)
            }
        case .putOff(let entry):
            PutOffLine(entry: entry, context: context)
        case nil:
            EmptyView()
        }
        NeedsYouAfter(zone: context.zone)
    }
}

/// The card of a thing that has none of its own.
private struct NeedsYouCardView: View {
    let card: NeedsYouCard
    let entry: AttentionEntry
    let context: ScreenContext
    @Environment(\.needsYouPresses) private var presses

    var body: some View {
        AskCard(NeedsYouWords.needsYou) {
            NeedsYouTextView(text: card.title, role: .askTitle)
        } exact: {
            EmptyView()
        } why: {
            if let why = card.why { NeedsYouTextView(text: why, role: .askWhy) }
        } actions: {
            FlowRow(spacing: Space.blocks, packedTo: .trailing) {
                LaterPress(entry: entry, context: context)
                if let run = card.again {
                    press(NeedsYouWords.runAgain, when: presses?.again) {
                        await presses?.runAgain(run)
                    }
                }
                DonePress(run: card.done)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
    }
}

/// A button of the card, off while its act is on its way or can't be sent.
@MainActor private func press<Params, Returns>(
    _ words: AppWords, when control: ActControl<Params, Returns>?,
    _ act: @escaping @MainActor () async -> Void
) -> some View {
    Button(words.text) { Task { await act() } }
        .buttonStyle(.canvas(.line, height: .small))
        .disabled(control?.state.isAtAnEnd != true)
}

/// "Later", on the card of a thing that can be put off.
struct LaterPress: View {
    /// The thing. Nil when the service doesn't list what the card asks.
    let entry: AttentionEntry?
    let context: ScreenContext
    @Environment(\.needsYouPresses) private var presses

    var body: some View {
        if let entry, let later = presses?.later,
            canBePutOff(entry, now: context.now(), zone: context.zone)
        {
            TextLink(NeedsYouWords.later) {
                Task { await presses?.putOff(entry, now: context.now(), zone: context.zone) }
            }
            .disabled(!later.state.isAtAnEnd)
        }
    }
}

/// "Done", on the card of what a run left.
struct DonePress: View {
    /// The run. Nil on the card of anything else.
    let run: RunId?
    @Environment(\.needsYouPresses) private var presses

    var body: some View {
        if let run {
            press(NeedsYouWords.done, when: presses?.done) { await presses?.markDone(run) }
        }
    }
}

/// When a thing that was put off comes up again, and the way to bring it back
/// before that.
private struct PutOffLine: View {
    let entry: AttentionEntry
    let context: ScreenContext
    @Environment(\.needsYouPresses) private var presses

    var body: some View {
        if let until = entry.putOffUntil {
            FlowRow(spacing: Space.inControl) {
                Phrase(
                    NeedsYouWords.comesUpAgain(until.date, now: context.now(), zone: context.zone),
                    .note)
                TextLink(NeedsYouWords.bringBack) {
                    Task { await presses?.bringBack(entry) }
                }
                .disabled(presses?.bringBack?.state.isAtAnEnd != true)
            }
        }
    }
}

/// What the page's last press came to, when it was not simply done.
struct NeedsYouAfter: View {
    let zone: DrawingZone
    @Environment(\.needsYouPresses) private var presses

    var body: some View {
        if let later = presses?.later { PageActAfter(control: later, zone: zone, pressAgain: nil) }
        if let back = presses?.bringBack {
            PageActAfter(control: back, zone: zone, pressAgain: nil)
        }
        if let done = presses?.done { PageActAfter(control: done, zone: zone, pressAgain: nil) }
        if let again = presses?.again { PageActAfter(control: again, zone: zone, pressAgain: nil) }
    }
}

/// On the page of an account, which answers what it needs itself: what that
/// is, with "Later", or when it comes up again.
struct AccountNeedsYou: View {
    let context: ScreenContext

    var body: some View {
        if case .connector(let server) = context.navigation.current {
            let place = NeedsYouPlace.account(server)
            let store = context.source.store
            if case .waits(let entry)? = needsYouHere(place, store: store, now: context.now()) {
                FlowRow(spacing: Space.blocks) {
                    Phrase(NeedsYouWords.needsYou, .needsYou)
                    LaterPress(entry: entry, context: context)
                }
                NeedsYouAfter(zone: context.zone)
            } else {
                NeedsYouHereView(place: place, context: context)
            }
        }
    }
}
