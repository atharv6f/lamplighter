// A band across the top of the page that says the state of the service: in
// safe mode, not running, or a calm word. A dot and a line, and the controls
// the screen hands in.

import SwiftUI
import Words

/// What a band says.
public enum BandKind: Sendable, CaseIterable {
    /// Lamplighter is in safe mode, or the model on this Mac does not
    /// answer: amber.
    case safe
    /// The service is not running: the failure's colours.
    case down
    /// A calm word, with nothing wrong.
    case calm
}

/// A band across the top of the page.
public struct Band<Actions: View>: View {
    let kind: BandKind
    let words: AppWords
    let actions: Actions

    /// The band, with its controls at its right.
    public init(
        _ kind: BandKind, _ words: AppWords, @ViewBuilder actions: () -> Actions = { EmptyView() }
    ) {
        self.kind = kind
        self.words = words
        self.actions = actions()
    }

    /// The ground, the border, the words' colour and the dot of each kind.
    private var look: (ground: Color, border: Color, words: Color, dot: DotKind) {
        switch kind {
        case .safe: (Palette.amberBg, Palette.amber, Palette.amberInk, .needs)
        case .down: (Palette.failBg, Palette.failLine, Palette.failInk, .fail)
        case .calm: (Palette.fill, Palette.line, Palette.ink2, .work)
        }
    }

    /// A band that needs the owner leads with a warning sign, one about a
    /// failure with a cross, and a calm one with its dot.
    @ViewBuilder private var mark: some View {
        switch kind {
        case .safe: IconView(.warning, size: .size14).foregroundStyle(look.words)
        case .down: IconView(.failed, size: .size14).foregroundStyle(look.words)
        case .calm: Dot(look.dot, size: .size9)
        }
    }

    /// The band.
    public var body: some View {
        HStack(spacing: Space.inCard) {
            mark
            Text(verbatim: words.text)
                .textStyle(.body)
                .foregroundStyle(look.words)
                .frame(maxWidth: .infinity, alignment: .leading)
            actions
        }
        .padding(.vertical, Space.blocks)
        .padding(.horizontal, Space.parts)
        .background(look.ground)
        .overlay(alignment: .bottom) { Rectangle().fill(look.border).frame(height: 1) }
    }
}
