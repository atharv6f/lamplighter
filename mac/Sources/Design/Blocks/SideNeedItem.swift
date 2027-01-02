// A row of what needs the owner in the side menu: a chat, a job or an account
// that waits, with what it needs under its name.

import SwiftUI
import Words

/// One row of the list. Its name and what it needs are records' words, or
/// the app's, so the screen hands both in as views.
public struct SideNeedItem<Name: View, Need: View>: View {
    let icon: Icon
    let isHere: Bool
    let action: () -> Void
    let name: Name
    let need: Need
    @Environment(\.rowShowsDots) private var showsDots

    /// The row: the icon of what waits, whether its page is open, what
    /// pressing it does, its name, and what it needs.
    public init(
        icon: Icon, isHere: Bool, action: @escaping () -> Void,
        @ViewBuilder name: () -> Name, @ViewBuilder need: () -> Need
    ) {
        self.icon = icon
        self.isHere = isHere
        self.action = action
        self.name = name()
        self.need = need()
    }

    /// The icon, then the name over what it needs. A long need takes two
    /// lines: what is asked is the reason to open it.
    public var body: some View {
        Button(action: action) {
            HStack(alignment: .top, spacing: Space.blocks) {
                IconView(icon, size: .size16)
                    .foregroundStyle(isHere ? Palette.ink : Palette.ink3)
                    .frame(height: TextStyle.body.lineHeight)
                VStack(alignment: .leading, spacing: 0) {
                    // The dots of the row's menu stand on the name's line. What
                    // it needs keeps its width: a line more would move the rows
                    // below while the pointer is on this one.
                    HStack(spacing: 0) {
                        name.lineLimit(1).frame(maxWidth: .infinity, alignment: .leading)
                        if showsDots { Color.clear.frame(width: rowDots, height: 1) }
                    }
                    need.lineLimit(2)
                }
                .truncationMode(.tail)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.blocks)
            .background(
                RoundedRectangle(cornerRadius: Radius.control)
                    .fill(isHere ? Palette.picked : .clear)
            )
            .contentShape(RoundedRectangle(cornerRadius: Radius.control))
        }
        .buttonStyle(.press(.card(radius: Radius.control)))
        .tellsTheSideMenuOfTheKeyboard()
    }
}
