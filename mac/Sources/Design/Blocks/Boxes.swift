// The canvas's boxes for text: the service's own notice in a chat, text that
// came from outside with its source, an exact action as it will be done, and
// saved text shown as it is, line by line.

import SwiftUI
import Words

/// The service's own words about a run, never the model's: set apart by a
/// rule at the left, with the controls the screen hands in under them.
public struct Notice<Content: View, Actions: View>: View {
    let words: Content
    let actions: Actions
    @Environment(\.ground) private var ground

    /// The notice of a view the screen hands in, such as the service's own
    /// words, set in the notice's role, and its controls.
    public init(
        @ViewBuilder words: () -> Content, @ViewBuilder actions: () -> Actions = { EmptyView() }
    ) {
        self.words = words()
        self.actions = actions()
    }

    /// The notice.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            words
            // Asked of the views made, not of their type: a screen whose
            // choices come and go may make none, and an empty row would
            // still take its space under the words.
            Group(subviews: actions) { made in
                if !made.isEmpty {
                    HStack(spacing: Space.related) { made }
                }
            }
        }
        .padding(.vertical, Space.inControl)
        .padding(.leading, Space.inCard)
        .overlay(alignment: .leading) {
            Rectangle().fill(ground == .night ? Palette.nline : Palette.soft).frame(width: 2)
        }
    }
}

extension Notice where Content == Phrase {
    /// The notice of words the app wrote, and its controls.
    public init(_ words: AppWords, @ViewBuilder actions: () -> Actions = { EmptyView() }) {
        self.init(words: { Phrase(words, .notice) }, actions: actions)
    }
}

/// Text that came from outside: always shown as data, in a dashed box, under
/// a line that says where it came from.
public struct OutsideBox<Content: View>: View {
    let source: AppWords
    let content: Content

    /// The box, under the app's words for where its text came from.
    public init(from source: AppWords, @ViewBuilder content: () -> Content) {
        self.source = source
        self.content = content()
    }

    /// The box.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(source, .outsideSource)
            content
        }
        .padding(.vertical, Space.blocks)
        .padding(.horizontal, Space.inCard)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.bg))
        .overlay(
            RoundedRectangle(cornerRadius: Radius.control)
                .strokeBorder(Palette.soft, style: StrokeStyle(lineWidth: 1, dash: [3, 3])))
    }
}

/// What the web gave, such as a page's words: light, under a globe and a line
/// that says where it came from, so it never reads as Lamplighter's own.
public struct WebBox<Content: View>: View {
    let source: AppWords
    let content: Content

    /// The box, under the app's words for where its text came from.
    public init(from source: AppWords, @ViewBuilder content: () -> Content) {
        self.source = source
        self.content = content()
    }

    /// The box.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(source, .outsideSource, icon: .web)
            content
        }
        .padding(Space.blocks)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.side))
        .overlay(
            RoundedRectangle(cornerRadius: Radius.control).strokeBorder(Palette.line, lineWidth: 1))
    }
}

/// An action exactly as it will be done, on a soft ground.
public struct ExactBox<Content: View>: View {
    let content: Content

    /// The box around its lines.
    public init(@ViewBuilder content: () -> Content) {
        self.content = content()
    }

    /// The box.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) { content }
            .padding(.vertical, Space.blocks)
            .padding(.horizontal, Space.inCard)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.fill))
    }
}

/// Saved text shown as it is: a script, a change, what a model was sent.
public struct CodeBox<Content: View>: View {
    let content: Content

    /// The box around its lines.
    public init(@ViewBuilder content: () -> Content) {
        self.content = content()
    }

    /// The box.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) { content }
            .padding(.vertical, Space.inCard)
            .padding(.horizontal, Space.inCard)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.fill))
    }
}

/// What a line of a change is.
public enum ChangeKind: Sendable, CaseIterable {
    case added, removed, kept, hunk
}

/// One line of a change: its sign, then the line, both in the mono
/// typeface. The line is a view, so it can be a record's text. A line the
/// change adds stands on a green tint and one it removes on a red one, so
/// lines one under another read as one band, and each keeps its sign, so
/// the change reads without the colours too. Every page that shows a
/// change draws it in this one look.
public struct ChangeLine<Line: View>: View {
    let kind: ChangeKind
    let line: Line

    /// The line, of a kind.
    public init(_ kind: ChangeKind, @ViewBuilder line: () -> Line) {
        self.kind = kind
        self.line = line()
    }

    private var colour: Color {
        switch kind {
        case .added: Palette.teal
        case .removed: Palette.fail
        case .kept: Palette.ink2
        case .hunk: Palette.ink3
        }
    }

    private var tint: Color {
        switch kind {
        case .added: Palette.addedBg
        case .removed: Palette.failBg
        case .kept, .hunk: .clear
        }
    }

    private var sign: String {
        switch kind {
        case .added: "+"
        case .removed: "-"
        case .kept, .hunk: " "
        }
    }

    /// The sign in a narrow column, then the line.
    public var body: some View {
        HStack(alignment: .top, spacing: Space.related) {
            Text(verbatim: sign).frame(width: 12, alignment: .leading)
            line.frame(maxWidth: .infinity, alignment: .leading)
        }
        .textStyle(.code)
        .foregroundStyle(colour)
        .padding(.horizontal, Space.inControl)
        .background(tint)
    }
}

/// A character a reader cannot see, spelled out in a small amber box.
public struct UnseenMark: View {
    let name: AppWords

    /// The mark, with the character's spelled-out name.
    public init(_ name: AppWords) {
        self.name = name
    }

    /// The mark.
    public var body: some View {
        Text(verbatim: name.text)
            .textStyle(.small.inMono)
            .foregroundStyle(Palette.amberInk)
            .fixedSize()
            .padding(.horizontal, Space.related)
            .background(RoundedRectangle(cornerRadius: Radius.small).fill(Palette.amberBg))
            .overlay(RoundedRectangle(cornerRadius: Radius.small).strokeBorder(Palette.amber))
            .padding(.horizontal, Space.inControl)
    }
}

/// A box on the side menu's ground, set apart from the page's white: what is
/// happening now in a job's run, or on the activity board's card.
public struct SideBox<Content: View>: View {
    let content: Content

    /// The box around its parts.
    public init(@ViewBuilder content: () -> Content) {
        self.content = content()
    }

    /// The box.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) { content }
            .padding(.top, Space.inCard)
            .padding(.horizontal, Space.cards)
            .padding(.bottom, Space.cards)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.side))
    }
}
