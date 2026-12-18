// A row that wraps onto a next line when its parts do not fit, as the
// canvas's rows with `flex-wrap` do: a line under a reply, the controls under
// the composer.

import SwiftUI

/// Lays its parts out left to right, starting a new line when the next part
/// would pass the right edge. Each part keeps its own size.
public struct FlowRow: Layout {
    let spacing: CGFloat
    let lineSpacing: CGFloat

    /// A row with `spacing` between parts and `lineSpacing` between lines.
    public init(spacing: CGFloat, lineSpacing: CGFloat = Space.related) {
        self.spacing = spacing
        self.lineSpacing = lineSpacing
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
        for line in arrange(subviews, within: bounds.width) {
            var x = bounds.minX
            for index in line.parts {
                let size = subviews[index].sizeThatFits(.unspecified)
                subviews[index].place(
                    at: CGPoint(x: x, y: y + (line.height - size.height) / 2),
                    proposal: ProposedViewSize(size))
                x += size.width + spacing
            }
            y += line.height + lineSpacing
        }
    }

    /// One line: which parts it holds, its width and its height.
    struct Line: Equatable {
        var parts: [Int] = []
        var width: CGFloat = 0
        var height: CGFloat = 0
    }

    private func arrange(_ subviews: Subviews, within width: CGFloat) -> [Line] {
        lines(of: subviews.map { $0.sizeThatFits(.unspecified) }, within: width)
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
