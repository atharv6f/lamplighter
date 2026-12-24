// The menu of a row in the side menu: three dots at the row's right while the
// pointer is over it, and the same entries on a right click. It is the Mac's
// own menu, not a `PageMenu`: the side menu is narrower than one, and would
// cut it off.

import SwiftUI
import Words

extension View {
    /// Gives a `SideItem` a menu. `words` is the tooltip of its dots.
    public func sideItemMenu(_ words: AppWords, @ViewBuilder entries: () -> some View)
        -> some View
    {
        modifier(SideItemMenu(words: words, entries: entries()))
    }

    /// Sets a field in the place of a `SideItem`, its words where the row's
    /// were and as tall as the row, so nothing moves when one takes the
    /// other's place.
    public func sideItemField(level: SideItemLevel) -> some View {
        padding(.vertical, level == .chatInFolder ? 0 : Space.inControl)
            .padding(.leading, sideItemLeading(level) - Space.related)
            .padding(.trailing, Space.inControl)
    }
}

/// How far the words of a side row at this level are set in.
func sideItemLeading(_ level: SideItemLevel) -> CGFloat {
    level == .chatInFolder ? Space.parts : Space.blocks
}

/// How wide the dots are.
let sideItemDots: CGFloat = 23

private struct SideItemMenu<Entries: View>: ViewModifier {
    let words: AppWords
    let entries: Entries
    @State private var pointedAt = false

    func body(content: Content) -> some View {
        content
            .environment(\.sideItemShowsDots, pointedAt)
            .overlay(alignment: .trailing) { dots }
            .onHover { pointedAt = $0 }
            .contextMenu { entries }
    }

    /// The dots are there unseen while the pointer is elsewhere: taken away,
    /// they would take their open menu with them as the pointer goes into it.
    /// VoiceOver never meets them. The Mac's own menu button offers it no
    /// press, only a way to show the menu, and the row's right-click menu
    /// holds the same entries, which VoiceOver opens on the row itself.
    private var dots: some View {
        Menu {
            entries
        } label: {
            IconView(.more, size: .size15)
                .foregroundStyle(Palette.ink3)
                .frame(width: sideItemDots, height: sideItemDots)
                .contentShape(RoundedRectangle(cornerRadius: Radius.small))
        }
        .menuStyle(.button)
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .menuIndicator(.hidden)
        .fixedSize()
        .help(Text(verbatim: words.text))
        .accessibilityHidden(true)
        .opacity(pointedAt ? 1 : 0)
        .padding(.trailing, Space.related)
    }
}

extension EnvironmentValues {
    /// Whether a side row's dots show, in place of what it carries at its
    /// right.
    @Entry var sideItemShowsDots = false
}
