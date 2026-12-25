// A control drawn as an icon alone: the chat's "more" dots, a panel's close,
// the new folder's mark in the side menu. With no words on screen, VoiceOver
// hears the words the canvas puts in its label.

import SwiftUI
import Words

/// How big an icon control is.
public enum IconButtonSize: Sendable {
    /// A 16-point icon with room around it: a page's or a panel's control.
    case regular
    /// A 15-point icon, tighter: the control beside the side menu's heading.
    case small
}

/// A control drawn as an icon alone.
public struct IconButton: View {
    let icon: Icon
    let words: AppWords
    let tip: AppWords?
    let size: IconButtonSize
    let action: () -> Void
    @Environment(\.ground) private var ground

    /// The control: its icon, the words VoiceOver says for it, its tooltip
    /// when the words alone only name it, its size, and what pressing it
    /// does.
    public init(
        _ icon: Icon, _ words: AppWords, tip: AppWords? = nil, size: IconButtonSize = .regular,
        action: @escaping () -> Void
    ) {
        self.icon = icon
        self.words = words
        self.tip = tip
        self.size = size
        self.action = action
    }

    /// The icon in its ground's quiet colour, with room to press around it.
    public var body: some View {
        let shape = RoundedRectangle(cornerRadius: Radius.small)
        return Button(action: action) {
            IconView(icon, size: size == .regular ? .size16 : .size15)
                .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink3)
                .padding(size == .regular ? Space.related : Space.inControl)
                .contentShape(shape)
        }
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .tellsTheSideMenuOfTheKeyboard()
        .accessibilityLabel(Text(verbatim: words.text))
        .help(Text(verbatim: (tip ?? words).text))
    }
}
