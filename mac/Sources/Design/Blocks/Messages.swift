// The parts of a chat's talk: the owner's message on the right in a soft
// bubble, Lamplighter's reply as plain paragraphs, and the quiet line under a
// reply that says what the owner should know of it. Each holds views the screen
// hands in, since every word of them comes from the service.

import SwiftUI
import Words

/// A message the owner wrote, on the right. One that wasn't read yet has only
/// an outline.
public struct OwnerMessage<Content: View>: View {
    let isRead: Bool
    let content: Content
    @Environment(\.ground) private var ground

    /// The message.
    public init(isRead: Bool = true, @ViewBuilder content: () -> Content) {
        self.isRead = isRead
        self.content = content()
    }

    /// The bubble, on the right, at most a little over three quarters of the
    /// chat's width.
    public var body: some View {
        AtTheRight(part: 0.78) {
            content
                .textStyle(.reading)
                .foregroundStyle(ground == .night ? Palette.ntext : Palette.ink)
                .padding(.vertical, Space.blocks)
                .padding(.horizontal, Space.inCard)
                .background { bubble }
        }
    }
}

extension OwnerMessage {
    @ViewBuilder private var bubble: some View {
        let shape = RoundedRectangle(cornerRadius: Radius.large)
        if isRead {
            shape.fill(ground == .night ? Palette.night2 : Palette.bubble)
        } else {
            shape.strokeBorder(ground == .night ? Palette.nline : Palette.line2)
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
        VStack(alignment: .leading, spacing: Space.blocks) { content }
            .textStyle(.answer)
            .foregroundStyle(ground == .night ? Palette.ntext : Palette.ink)
            .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// The quiet line under a reply: how it came out, in a dot and a word when
/// there is something to say, then the rest.
public struct ProofLine<Rest: View>: View {
    let result: (kind: DotKind, words: AppWords)?
    let rest: Rest
    @Environment(\.ground) private var ground

    /// The line: the result if there is one, then the rest the screen hands
    /// in.
    public init(_ result: (kind: DotKind, words: AppWords)?, @ViewBuilder rest: () -> Rest) {
        self.result = result
        self.rest = rest()
    }

    /// The canvas draws the light ring in a paler line on the dark ground.
    private func shown(_ kind: DotKind) -> DotKind {
        ground == .night && kind == .light ? .nightLight : kind
    }

    /// The line, wrapping when it does not fit.
    public var body: some View {
        FlowRow(spacing: Space.inCard) {
            if let result {
                HStack(spacing: Space.related) {
                    Dot(shown(result.kind))
                    Text(verbatim: result.words.text)
                        .textStyle(.small)
                        .foregroundStyle(ground == .night ? Palette.ntext : Palette.ink2)
                }
            }
            rest
                .textStyle(.small)
                .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink3)
        }
    }
}
