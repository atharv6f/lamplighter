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
    @Entry public var fingerMark: FingerMarkSource? = nil
}

/// Gives the view that shows where to touch. It is a class and is made once, so
/// the environment can tell that it is the same one and draws no card again for
/// it. A closure put there by itself could not be compared.
@MainActor public final class FingerMarkSource {
    let view: () -> NSView

    /// Asks `view` for the mark each time a card shows it.
    public init(view: @escaping () -> NSView) {
        self.view = view
    }
}

/// What the mark on a card says to do.
enum FingerMarkState {
    /// The card waits for the finger.
    case waits
    /// The card would wait, after a click that says the owner looks at it.
    case needsClick
    /// The card would wait, were all of it in sight.
    case notInSight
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
                    hint(QuestionWords.showAllFirst, isShown: state == .notInSight)
                }
            }
        }
        .buttonStyle(.press(.link))
        .disabled(state == .off || state == .notInSight)
    }

    @ViewBuilder private var mark: some View {
        if state == .waits, let fingerMark {
            HeldView(view: fingerMark.view())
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

/// The mark alone, large, where the set-up asks for a first touch: Apple's own
/// while a touch is waited for, and otherwise the plain one.
struct LargeFingerMark: View {
    let waits: Bool
    @Environment(\.fingerMark) private var fingerMark

    var body: some View {
        Group {
            if waits, let fingerMark {
                HeldView(view: fingerMark.view())
            } else {
                IconView(.touchID, size: .size64).foregroundStyle(StreetPalette.ink)
            }
        }
        .frame(width: IconSize.size64.rawValue, height: IconSize.size64.rawValue)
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

/// Whether all of a card can be seen. SwiftUI does not say what a window or a
/// page that scrolls cuts off, and AppKit does, so an empty view of AppKit's lies
/// behind the card.
@MainActor final class CardSight {
    fileprivate let view = NSView()

    /// Whether no part of the card is cut off, to within a point, since sizes
    /// are rounded to pixels.
    var isWhole: Bool {
        view.window != nil && view.visibleRect.insetBy(dx: -1, dy: -1).contains(view.bounds)
    }
}

extension View {
    /// Lets `sight` say whether all of this view can be seen.
    func seen(by sight: CardSight) -> some View {
        background { HeldView(view: sight.view).accessibilityHidden(true) }
    }
}
