// A question over a page that must be answered before the page goes on, for
// something that cannot be taken back with one press. It is drawn in the
// window rather than as the Mac's own alert, because a view with no window
// cannot draw an alert, so one could not be in the gallery. Escape and a
// press on the page behind it take the question back.

import SwiftUI
import Words

/// The question: its title, its words, and the buttons under them.
public struct PageQuestion<Title: View, Line: View, Actions: View>: View {
    let title: Title
    let line: Line
    let actions: Actions
    let close: () -> Void
    @FocusState private var focused: Bool

    /// The question, and what taking it back does.
    public init(
        close: @escaping () -> Void, @ViewBuilder title: () -> Title,
        @ViewBuilder line: () -> Line, @ViewBuilder actions: () -> Actions
    ) {
        self.close = close
        self.title = title()
        self.line = line()
        self.actions = actions()
    }

    /// The card in the middle of the page, which is drawn darker behind it.
    /// It takes the keyboard when it opens, so Escape reaches it.
    public var body: some View {
        ZStack {
            Rectangle().fill(Palette.scrim)
                .contentShape(Rectangle())
                .onTapGesture(perform: close)
                .accessibilityHidden(true)
            card
        }
        .accessibilityElement(children: .contain)
        .accessibilityAddTraits(.isModal)
        // What is typed while the question is up is not for the page's message.
        .takesTheKeyboardFromTheComposer()
    }

    private var card: some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            VStack(alignment: .leading, spacing: Space.related) {
                title.role(.askTitle)
                line.role(.askWhy)
            }
            HStack(spacing: Space.related) {
                Spacer(minLength: 0)
                actions
            }
        }
        .padding(Space.cards)
        .frame(width: 420)
        .background(
            RoundedRectangle(cornerRadius: Radius.large).fill(Palette.sheet).dropShadow(.menu)
        )
        .focusable()
        .focusEffectDisabled()
        .focused($focused)
        .onAppear { focused = true }
        .onExitCommand(perform: close)
    }
}
