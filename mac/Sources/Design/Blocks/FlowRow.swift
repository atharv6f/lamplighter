// A row that wraps onto a next line when its parts do not fit, as the
// canvas's rows with `flex-wrap` do: a line under a reply, the controls under
// the composer. A part wider than the whole row, such as a long title, is
// offered the row's width, so its words wrap inside the row instead of
// running past its edge.

import SwiftUI

/// Lays its parts out left to right, starting a new line when the next part
/// would pass the right edge. Each part keeps its own size, but for one wider
/// than the row, which wraps to the row's width. Each line packs against
/// the row's leading edge, or its trailing one: a card's buttons sit at its
/// bottom right.
public struct FlowRow: Layout {
    let spacing: CGFloat
    let lineSpacing: CGFloat
    let packedTo: HorizontalEdge

    /// A row with `spacing` between parts and `lineSpacing` between lines,
    /// its lines packed to the edge given.
    public init(
        spacing: CGFloat, lineSpacing: CGFloat = Space.related,
        packedTo: HorizontalEdge = .leading
    ) {
        self.spacing = spacing
        self.lineSpacing = lineSpacing
        self.packedTo = packedTo
    }

    /// The width offered, or the parts side by side when none is, and the
    /// height of every line.
    public func sizeThatFits(
        proposal: ProposedViewSize, subviews: Subviews, cache: inout ()
    ) -> CGSize {
        let lines = arrange(subviews, within: proposal.width ?? .infinity)
        let width = lines.map(\.width).max() ?? 0
        let height =
            lines.map(\.height).reduce(0, +) + lineSpacing * CGFloat(max(lines.count - 1, 0))
        return CGSize(width: proposal.width ?? width, height: height)
    }

    /// Puts each part in its place, each line's parts centred on the line.
    public func placeSubviews(
        in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()
    ) {
        var y = bounds.minY
        let sizes = measure(subviews, within: bounds.width)
        for line in lines(of: sizes, within: bounds.width) {
            var x = start(of: line, from: bounds.minX, to: bounds.maxX)
            for index in line.parts {
                let size = sizes[index]
                subviews[index].place(
                    at: CGPoint(x: x, y: y + (line.height - size.height) / 2),
                    proposal: ProposedViewSize(size))
                x += size.width + spacing
            }
            y += line.height + lineSpacing
        }
    }

    /// Where a line's first part goes, between the row's two edges.
    func start(of line: Line, from minX: CGFloat, to maxX: CGFloat) -> CGFloat {
        switch packedTo {
        case .leading: minX
        case .trailing: max(minX, maxX - line.width)
        }
    }

    /// One line: which parts it holds, its width and its height.
    struct Line: Equatable {
        var parts: [Int] = []
        var width: CGFloat = 0
        var height: CGFloat = 0
    }

    private func arrange(_ subviews: Subviews, within width: CGFloat) -> [Line] {
        lines(of: measure(subviews, within: width), within: width)
    }

    /// Each part's size: its own, or, for a part wider than the row, the
    /// size it takes when offered the row's width.
    private func measure(_ subviews: Subviews, within width: CGFloat) -> [CGSize] {
        subviews.map { part in
            let ideal = part.sizeThatFits(.unspecified)
            let offer = Self.offer(toPartOf: ideal, within: width)
            return offer == .unspecified ? ideal : part.sizeThatFits(offer)
        }
    }

    /// What a part of this ideal size is offered: nothing, so it keeps its
    /// own size, or the row's width when it would not fit even on a line of
    /// its own.
    static func offer(toPartOf ideal: CGSize, within width: CGFloat) -> ProposedViewSize {
        ideal.width > width ? ProposedViewSize(width: width, height: nil) : .unspecified
    }

    /// Parts of these sizes split into lines no wider than `width`. A part
    /// wider than the whole width has a line of its own.
    func lines(of sizes: [CGSize], within width: CGFloat) -> [Line] {
        var lines: [Line] = []
        var line = Line()
        for (index, size) in sizes.enumerated() {
            if !line.parts.isEmpty && line.width + spacing + size.width > width {
                lines.append(line)
                line = Line()
            }
            line.width = line.parts.isEmpty ? size.width : line.width + spacing + size.width
            line.height = max(line.height, size.height)
            line.parts.append(index)
        }
        if !line.parts.isEmpty { lines.append(line) }
        return lines
    }
}
