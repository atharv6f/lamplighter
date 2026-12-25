// The menu of a row or a tile, in the side menu or on a page: three dots at the row's
// right while the pointer is over it, and the same entries on a right click.
// It is the Mac's own menu, not a `PageMenu`: the side menu is narrower than
// one, and would cut it off.

import SwiftUI
import Words

extension View {
    /// Gives a row or a tile a menu. `words` is the tooltip of its dots, which
    /// stand `inset` from the row's right edge, or at another `place`. What the
    /// row itself draws there is marked with `givesWayToRowDots`.
    public func rowMenu(
        _ words: AppWords, at place: Alignment = .trailing, inset: CGFloat = 0,
        @ViewBuilder entries: () -> some View
    ) -> some View {
        modifier(RowMenu(words: words, place: place, inset: inset, entries: entries()))
    }

    /// Hides what a row draws at its right while its menu's dots stand there.
    /// It keeps its place, so no words move under the pointer.
    public func givesWayToRowDots() -> some View {
        modifier(GivesWayToRowDots())
    }
}

/// How wide the dots are.
let rowDots: CGFloat = 23

private struct RowMenu<Entries: View>: ViewModifier {
    let words: AppWords
    let place: Alignment
    let inset: CGFloat
    let entries: Entries
    @State private var pointedAt = false

    func body(content: Content) -> some View {
        content
            .environment(\.rowShowsDots, pointedAt)
            .overlay(alignment: place) { dots }
            .onHover { pointedAt = $0 }
            .contextMenu { entries }
    }

    /// The dots are there unseen while the pointer is elsewhere: taken away,
    /// they would take their open menu with them as the pointer goes into it.
    /// VoiceOver never meets them. The Mac's own menu button offers it no
    /// press, only a way to show the menu, and the row's right-click menu
    /// holds the same entries, which VoiceOver opens on the row itself.
    /// Tab passes them too: it would stop on something unseen.
    private var dots: some View {
        Menu {
            entries
        } label: {
            IconView(.more, size: .size15)
                .foregroundStyle(Palette.ink3)
                .frame(width: rowDots, height: rowDots)
                .contentShape(RoundedRectangle(cornerRadius: Radius.small))
        }
        .menuStyle(.button)
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .menuIndicator(.hidden)
        .fixedSize()
        .focusable(false)
        .help(Text(verbatim: words.text))
        .accessibilityHidden(true)
        .opacity(pointedAt ? 1 : 0)
        .padding(inset)
    }
}

private struct GivesWayToRowDots: ViewModifier {
    @Environment(\.rowShowsDots) private var showsDots

    func body(content: Content) -> some View {
        content.opacity(showsDots ? 0 : 1)
    }
}

extension EnvironmentValues {
    /// Whether a row's dots show, in place of what it carries at its right.
    @Entry var rowShowsDots = false
}
