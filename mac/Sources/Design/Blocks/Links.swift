// The canvas's three kinds of link. A link does what its caller says when
// pressed: `Design` knows no route, so the screen hands in the action.

import SwiftUI
import Words

/// A link inside a page: words in the link's role that do something when
/// pressed.
public struct TextLink: View {
    let words: AppWords
    /// The icon before the words, for an act the icon board names, such as
    /// Try again.
    var icon: Icon?
    let action: () -> Void

    /// The link.
    public init(_ words: AppWords, action: @escaping () -> Void) {
        self.words = words
        self.action = action
    }

    /// The link, its words after an icon.
    public init(_ words: AppWords, icon: Icon, action: @escaping () -> Void) {
        self.init(words, action: action)
        self.icon = icon
    }

    /// The link, as a plain button.
    public var body: some View {
        Button(action: action) { Phrase(words, .link, icon: icon) }
            .buttonStyle(.press(.link))
            .accessibilityAddTraits(.isLink)
    }
}

/// A link that opens another program on this Mac, with the canvas's mark for
/// going outside the app.
public struct OutLink: View {
    let words: AppWords
    let action: () -> Void

    /// The link.
    public init(_ words: AppWords, action: @escaping () -> Void) {
        self.words = words
        self.action = action
    }

    /// The link, as a plain button.
    public var body: some View {
        Button(action: action) {
            HStack(spacing: Space.related) {
                Phrase(words, .link)
                IconView(.openOutside, size: .size13)
            }
            // The words keep their role's colour; the mark is a step quieter.
            .foregroundStyle(Palette.ink3)
        }
        .buttonStyle(.press(.link))
        .accessibilityAddTraits(.isLink)
    }
}

/// The link back to the page above, at the top of a page.
public struct BackLink: View {
    let words: AppWords
    let action: () -> Void

    /// The link, with the name of the page it goes back to.
    public init(_ words: AppWords, action: @escaping () -> Void) {
        self.words = words
        self.action = action
    }

    /// The link, as a plain button.
    public var body: some View {
        Button(action: action) {
            HStack(spacing: Space.related) {
                IconView(.back, size: .size14)
                Phrase(words, .back)
            }
            .foregroundStyle(Palette.ink3)
        }
        .buttonStyle(.press(.link))
    }
}
