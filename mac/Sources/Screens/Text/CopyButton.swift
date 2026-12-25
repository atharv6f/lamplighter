// The control that copies a text to this Mac's clipboard only, its words
// after the copy icon. It says "Copied", with a tick, for two seconds once
// the clipboard took the text, and VoiceOver says it too: a press that
// changed nothing on the page read as a press that did nothing.

import AppKit
import Design
import SwiftUI
import Words

/// "Copy", or "Copied" for a moment after a press. The text is asked for at
/// the press, so it is the text shown then.
struct CopyButton<Look: View>: View {
    let text: () -> String
    /// What the control says before a press.
    var words: AppWords = TextWords.copy
    /// The control's icon and words, in the look of the place it stands.
    let look: (Icon, AppWords) -> Look
    /// Whether the control says "Copied".
    @State private var copied = false

    /// What the control says now.
    private var shown: AppWords { copied ? TextWords.copied : words }

    var body: some View {
        Button {
            copied = copyForThisMacOnly(text(), to: NSPasteboard.general)
            if copied { announce(TextWords.copied) }
        } label: {
            look(copied ? .check : .copy, shown)
        }
        // On the button, so it has a name where the look is an icon alone:
        // VoiceOver skips the icon, and a name on the icon goes with it.
        .accessibilityLabel(Text(verbatim: shown.text))
        .task(id: copied) {
            guard copied else { return }
            // The sleep fails only when the control goes, and then the words
            // go with it.
            try? await Task.sleep(for: .seconds(2))
            copied = false
        }
    }
}

/// Has VoiceOver say the words at once, wherever its cursor is.
@MainActor func announce(_ words: AppWords) {
    NSAccessibility.post(
        element: NSApplication.shared, notification: .announcementRequested,
        userInfo: [
            .announcement: words.text,
            .priority: NSAccessibilityPriorityLevel.high.rawValue,
        ])
}

/// An icon and words on a button that sets their colour itself, such as a
/// canvas button.
struct IconWords: View {
    let icon: Icon
    let words: AppWords

    var body: some View {
        HStack(spacing: Space.inControl) {
            IconView(icon, size: .size13)
            Text(verbatim: words.text)
        }
    }
}
