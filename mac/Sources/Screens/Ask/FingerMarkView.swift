// The mark on a card that waits for the owner's finger, and the environment
// value the app hands Apple's own mark through: the screens know no adapter.

import AppKit
import Core
import Design
import SwiftUI
import Words

extension EnvironmentValues {
    /// Gives the view that shows where to touch while a card waits. There is
    /// one, as one card waits at a time. Nil where nothing waits, as in the
    /// gallery, which draws the plain mark.
    @Entry public var fingerMark: (@MainActor @Sendable () -> NSView)? = nil
}

/// What the mark on a card says to do.
enum FingerMarkState {
    /// The card waits for the finger.
    case waits
    /// The card would wait, after a click that says the owner looks at it.
    case needsClick
    /// The card takes no yes now.
    case off
}

/// Where to touch, beside what the touch says yes to. Every state takes the
/// same space: a card that changes its size takes no yes for a second, and
/// would go on doing so if the wait itself changed it.
struct FingerMarkView: View {
    let yes: AppWords
    let state: FingerMarkState
    /// The owner clicked the mark.
    let clicked: () -> Void
    @Environment(\.fingerMark) private var fingerMark

    var body: some View {
        Button(action: clicked) {
            HStack(spacing: Space.inCard) {
                mark
                    .frame(width: IconSize.size24.rawValue, height: IconSize.size24.rawValue)
                Phrase(yes, state == .waits ? .itemTitle : .askedTitle)
                ZStack(alignment: .leading) {
                    hint(QuestionWords.touchTheKey, isShown: state == .waits)
                    hint(QuestionWords.clickFirst, isShown: state == .needsClick)
                }
            }
        }
        .buttonStyle(.press(.link))
        .disabled(state == .off)
    }

    @ViewBuilder private var mark: some View {
        if state == .waits, let fingerMark {
            HeldView(view: fingerMark())
        } else {
            IconView(.touchID, size: .size24)
                .foregroundStyle(state == .waits ? Palette.ink : Palette.ink3)
        }
    }

    private func hint(_ words: AppWords, isShown: Bool) -> some View {
        Phrase(words, .said)
            .opacity(isShown ? 1 : 0)
            .accessibilityHidden(!isShown)
    }
}

/// An AppKit view that is kept elsewhere, put on the screen.
private struct HeldView: NSViewRepresentable {
    let view: NSView

    func makeNSView(context: Context) -> NSView {
        let place = NSView()
        place.addSubview(view)
        return place
    }

    func updateNSView(_ place: NSView, context: Context) {
        view.frame = place.bounds
        view.autoresizingMask = [.width, .height]
    }
}
