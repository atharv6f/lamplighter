// A sheet drawn inside the window: a card over the page, which waits for an
// answer. It is a block, not the Mac's own sheet, for the reason `PageMenu`
// is one: a view with no window cannot draw a native sheet, so a native one
// could not be in the gallery. Escape does what its "Cancel" does. A click
// outside does nothing, so what the owner typed is not lost to a slip.

import SwiftUI
import Words

/// A sheet: its title with "Cancel" at the right, then its parts.
public struct PageSheet<Title: View, Content: View>: View {
    let title: Title
    let cancelWords: AppWords?
    let cancel: () -> Void
    let content: Content

    /// The sheet, what its way out says and does, its title set in the
    /// title's role, such as a record's text, and its parts. With no words
    /// there is no way out at the title: the parts have their own.
    public init(
        cancel cancelWords: AppWords?, action: @escaping () -> Void,
        @ViewBuilder title: () -> Title, @ViewBuilder content: () -> Content
    ) {
        self.title = title()
        self.cancelWords = cancelWords
        cancel = action
        self.content = content()
    }

    /// The card near the window's top, over a shade on everything else.
    public var body: some View {
        ZStack(alignment: .top) {
            // It takes every click, so nothing under the sheet is pressed.
            Palette.scrim
                .contentShape(Rectangle())
                .onTapGesture {}
                .accessibilityHidden(true)
            card
                .padding(.horizontal, Space.parts)
                .padding(.vertical, Space.page)
        }
        .ignoresSafeArea()
        .accessibilityElement(children: .contain)
        .accessibilityAddTraits(.isModal)
        // What is typed while the sheet is up is not for the page's message.
        .takesTheKeyboardFromTheComposer()
    }

    private var card: some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            HStack(spacing: Space.inCard) {
                title
                    .frame(maxWidth: .infinity, alignment: .leading)
                if let cancelWords {
                    TextLink(cancelWords, action: cancel)
                        .keyboardShortcut(.cancelAction)
                }
            }
            content
        }
        .padding(Space.cards)
        .frame(maxWidth: 560, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: Radius.large).fill(Palette.bg).dropShadow(.menu))
    }
}

extension PageSheet where Title == Phrase {
    /// The sheet of words the app wrote.
    public init(
        _ title: AppWords, cancel cancelWords: AppWords?, action: @escaping () -> Void,
        @ViewBuilder content: () -> Content
    ) {
        self.init(
            cancel: cancelWords, action: action, title: { Phrase(title, .askTitle) },
            content: content)
    }
}
