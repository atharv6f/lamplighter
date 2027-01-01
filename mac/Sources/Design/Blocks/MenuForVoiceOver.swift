// What VoiceOver meets of a menu that is drawn as an icon alone.

import SwiftUI
import Words

extension View {
    /// Makes the Mac's own menu, drawn as an icon, an element with this name.
    /// Without one it isn't there at all for VoiceOver. The element offers no
    /// press either, so `entries`, those of the menu that can be chosen now,
    /// are among its actions.
    public func menuForVoiceOver(
        _ words: AppWords, @ViewBuilder entries: () -> some View
    ) -> some View {
        accessibilityElement(children: .ignore)
            .accessibilityLabel(Text(verbatim: words.text))
            .accessibilityAddTraits(.isButton)
            .accessibilityActions(entries)
    }
}
