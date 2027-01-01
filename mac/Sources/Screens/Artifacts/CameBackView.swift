// The changes that were made to a copy in another app, over the artifact's page:
// each beside what the owner has now, with a tick for the ones to take in.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The list of changes, and the two ways to settle it.
struct CameBackView: View {
    let copy: ArtifactSend
    let came: CameBack
    let back: ComingBack
    let zone: DrawingZone
    let now: Date
    /// Called once they are settled, so that the page shows it.
    let settled: () async -> Void

    /// About this much of the window is left to the page itself.
    private static let mostHeight: CGFloat = 320

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Phrase(SendOutWords.changes(came.changes.count, in: copy.place), .itemTitle)
            if let at = came.changedAt {
                Phrase(SendOutWords.saved(at, now: now, in: zone), .note)
            }
        }
        ScrollView {
            LazyVStack(alignment: .leading, spacing: Space.inCard) {
                ForEach(came.changes, id: \.id) { change in
                    CameBackRow(
                        change: change, place: copy.place, isPicked: back.picked.contains(change.id)
                    ) { back.turn(change) }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(maxHeight: Self.mostHeight)
        if came.shownOnly { Phrase(SendOutWords.shownOnly, .note) }
        if let press = back.press {
            PageActAfter(
                control: press, zone: zone,
                tryAgain: { if await back.tryAgain() { await settled() } }, pressAgain: nil)
        }
        FlowRow(spacing: Space.blocks, packedTo: .trailing) {
            Button(SendOutWords.leaveOut.text) {
                Task { if await back.leaveOut() { await settled() } }
            }
            .buttonStyle(.canvas(.line, height: .small))
            Button(SendOutWords.takeIn.text) {
                Task { if await back.takeIn() { await settled() } }
            }
            .buttonStyle(.canvas(.ink, height: .small))
            .disabled(back.picked.isEmpty)
        }
        .disabled(back.press.map { !$0.state.isAtAnEnd } ?? false)
    }
}

/// One change. Pressing it anywhere picks it, or takes that back.
private struct CameBackRow: View {
    let change: CameBackChange
    let place: SendPlace
    let isPicked: Bool
    let turn: () -> Void

    var body: some View {
        Button(action: turn) {
            HStack(alignment: .top, spacing: Space.related) {
                TickBox(isTicked: isPicked)
                VStack(alignment: .leading, spacing: Space.inControl) {
                    Phrase(SendOutWords.sort(change), .itemTitle)
                    if change.both { Phrase(SendOutWords.both, .notice) }
                    if !change.old.text.isEmpty { said(SendOutWords.yours, change.old) }
                    if !change.new.text.isEmpty { said(SendOutWords.theirs(place), change.new) }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .accessibilityAddTraits(isPicked ? .isSelected : [])
    }

    private func said(_ whose: AppWords, _ words: MarkedText) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Phrase(whose, .note)
            MarkedTextView(words, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
        }
    }
}

/// What a look that the owner pressed for said, when it found no change.
struct LookSaid: View {
    let back: ComingBack

    var body: some View {
        switch back.state {
        case .looking: Phrase(SendOutWords.looking, .note)
        case .nothingNew(let shownOnly):
            Phrase(shownOnly ? SendOutWords.shownOnly : SendOutWords.nothingNew, .note)
        case .trouble(.app(let words)): Phrase(words, .notice)
        case .trouble(.service(let words)):
            MarkedTextView(words, role: .note, outsideLabel: ShellWords.fromOutside)
        case .quiet, .changed: EmptyView()
        }
    }
}
