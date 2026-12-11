// The parts of a chat's talk: the owner's message on the right in a soft
// bubble, Lamplighter's reply as plain paragraphs, and the quiet line under a
// reply that says how it was checked. Each holds views the screen hands in,
// since every word of them comes from the service.

import SwiftUI
import Words

/// A message the owner wrote, on the right.
public struct OwnerMessage<Content: View>: View {
    let content: Content
    @Environment(\.ground) private var ground

    /// The message.
    public init(@ViewBuilder content: () -> Content) {
        self.content = content()
    }

    /// The bubble, on the right, at most a little over three quarters of the
    /// chat's width.
    public var body: some View {
        AtTheRight(part: 0.78) {
            content
                .textStyle(.ui(.size15Half, line: .line25))
                .foregroundStyle(ground == .night ? Palette.ntext : Palette.ink)
                .padding(.vertical, 11)
                .padding(.horizontal, 18)
                .background(
                    RoundedRectangle(cornerRadius: Radius.r20)
                        .fill(ground == .night ? Palette.night2 : Palette.fill)
                )
        }
    }
}

/// Puts its one part at the right of the width it is given, no wider than a
/// part of that width, as the canvas's `max-width` with `align-self: flex-end`
/// does.
private struct AtTheRight: Layout {
    let part: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? .infinity
        let inside =
            subviews.first?.sizeThatFits(
                ProposedViewSize(width: width * part, height: nil)) ?? .zero
        return CGSize(width: proposal.width ?? inside.width, height: inside.height)
    }

    func placeSubviews(
        in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()
    ) {
        guard let bubble = subviews.first else { return }
        let size = bubble.sizeThatFits(ProposedViewSize(width: bounds.width * part, height: nil))
        bubble.place(
            at: CGPoint(x: bounds.maxX - size.width, y: bounds.minY),
            proposal: ProposedViewSize(size))
    }
}

/// Lamplighter's reply: its paragraphs, one under another.
public struct Reply<Content: View>: View {
    let content: Content
    @Environment(\.ground) private var ground

    /// The reply.
    public init(@ViewBuilder content: () -> Content) {
        self.content = content()
    }

    /// The paragraphs.
    public var body: some View {
        VStack(alignment: .leading, spacing: 12) { content }
            .textStyle(.ui(.size15Half, line: .line26))
            .foregroundStyle(ground == .night ? Palette.ntext : Palette.ink)
            .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// The quiet line under a reply: the verdict in a dot and a word, then what
/// can be opened.
public struct ProofLine<Rest: View>: View {
    let kind: DotKind
    let words: AppWords
    let rest: Rest
    @Environment(\.ground) private var ground

    /// The line: the verdict, then the rest the screen hands in.
    public init(_ kind: DotKind, _ words: AppWords, @ViewBuilder rest: () -> Rest) {
        self.kind = kind
        self.words = words
        self.rest = rest()
    }

    /// The canvas draws the light ring in a paler line on the dark ground.
    private var shownKind: DotKind {
        ground == .night && kind == .light ? .nightLight : kind
    }

    /// The line, wrapping when it does not fit.
    public var body: some View {
        FlowRow(spacing: 18) {
            HStack(spacing: 8) {
                Dot(shownKind)
                Text(verbatim: words.text)
                    .textStyle(.ui(.size13Half, .medium, line: .line20))
                    .foregroundStyle(ground == .night ? Palette.ntext : Palette.ink2)
            }
            rest
                .textStyle(.ui(.size13Half, line: .line20))
                .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink3)
        }
    }
}
