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
        VStack(alignment: .leading, spacing: 12) {
            words
            if Actions.self != EmptyView.self {
                HStack(spacing: 8) { actions }
            }
        }
        .padding(.vertical, 2)
        .padding(.leading, 16)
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
/// the name of where it came from.
public struct OutsideBox<Content: View>: View {
    let source: AppWords
    let content: Content

    /// The box, with where its text came from.
    public init(from source: AppWords, @ViewBuilder content: () -> Content) {
        self.source = source
        self.content = content()
    }

    /// The box.
    public var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Phrase(source, .outsideSource)
            content
        }
        .padding(.vertical, 12)
        .padding(.horizontal, 14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: Radius.r10).fill(Palette.bg))
        .overlay(
            RoundedRectangle(cornerRadius: Radius.r10)
                .strokeBorder(Palette.soft, style: StrokeStyle(lineWidth: 1, dash: [3, 3])))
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
        VStack(alignment: .leading, spacing: 4) { content }
            .padding(.vertical, 12)
            .padding(.horizontal, 14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: Radius.r10).fill(Palette.fill))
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
        VStack(alignment: .leading, spacing: 2) { content }
            .padding(.vertical, 14)
            .padding(.horizontal, 16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: Radius.r10).fill(Palette.fill))
    }
}

/// What a line of a change is.
public enum ChangeKind: Sendable, CaseIterable {
    case added, removed, kept, hunk
}

/// One line of a change: its sign, then the line, both in the mono
/// typeface. The line is a view, so it can be a record's text.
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

    private var sign: String {
        switch kind {
        case .added: "+"
        case .removed: "-"
        case .kept, .hunk: " "
        }
    }

    /// The sign in a narrow column, then the line.
    public var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Text(verbatim: sign).frame(width: 12, alignment: .leading)
            line.frame(maxWidth: .infinity, alignment: .leading)
        }
        .textStyle(.mono(.size13, line: .line20))
        .foregroundStyle(colour)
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
            .textStyle(.mono(.size12, line: .line18))
            .foregroundStyle(Palette.amberInk)
            .fixedSize()
            .padding(.horizontal, 6)
            .background(RoundedRectangle(cornerRadius: Radius.r4).fill(Palette.amberBg))
            .overlay(RoundedRectangle(cornerRadius: Radius.r4).strokeBorder(Palette.amber))
            .padding(.horizontal, 4)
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
        VStack(alignment: .leading, spacing: 10) { content }
            .padding(.top, 20)
            .padding(.horizontal, 22)
            .padding(.bottom, 22)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: Radius.r16).fill(Palette.side))
    }
}
