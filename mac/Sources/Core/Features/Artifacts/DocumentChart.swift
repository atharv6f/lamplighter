// A chart of a document, drawn as lines or as bars.

import Foundation
import LinkRecords
import Words

/// A chart of a document, as a drawing in its page.
enum DocumentChart {
    // The drawing's own units. The page makes it as wide as the text.
    private static let width = 640.0
    private static let height = 240.0
    private static let top = 18.0
    private static let bottom = 32.0
    private static let widestBar = 24.0
    private static let gap = 2.0
    /// About the width of one letter of a label.
    private static let letter = 6.4

    /// What a chart shows, read from its part.
    private struct Shown {
        let isBars: Bool
        let title: String
        let series: [String]
        let names: [String]
        /// The numbers of each name, one for each series.
        let rows: [[Double]]

        init?(_ part: ArtifactPart) {
            let columns = part.body["columns"]?.items.map { $0.string ?? "" } ?? []
            let lines = part.body["rows"]?.items.map(\.items) ?? []
            names = lines.map { $0.first?.string ?? "" }
            rows = lines.map { $0.dropFirst().compactMap(\.number) }
            series = Array(columns.dropFirst())
            isBars = part.text("type") == "bar"
            title = part.text("title") ?? ""
            let count = series.count
            guard count > 0, !rows.isEmpty, rows.allSatisfy({ $0.count == count }) else {
                return nil
            }
        }
    }

    /// The chart, or the words in its place when it can't be drawn.
    static func text(of part: ArtifactPart) -> String {
        let opening = "<figure contenteditable=\"false\" \(DocumentPage.named(part))>"
        guard let shown = Shown(part) else {
            let written = DocumentPage.escaped(part.text("broken") ?? "")
            let why = DocumentPage.escaped(ArtifactWords.chartCannotBeDrawn.text)
            return
                "\(opening)<p class=\"why\">\(why)</p><pre><code>\(written)</code></pre></figure>"
        }
        let title =
            shown.title.isEmpty
            ? "" : "<figcaption>\(DocumentPage.escaped(shown.title))</figcaption>"
        return "\(opening)\(title)\(key(shown))\(drawing(shown))</figure>"
    }

    /// Which line or bar is which. One alone is named by the title.
    private static func key(_ shown: Shown) -> String {
        guard shown.series.count > 1 else { return "" }
        let names = shown.series.enumerated().map { at, name in
            let mark =
                shown.isBars
                ? "<rect class=\"bar s\(at)\" x=\"6\" width=\"10\" height=\"10\" rx=\"2\"/>"
                : "<path class=\"line s\(at)\" d=\"M1 5H21\"/>"
            return "<span><svg viewBox=\"0 0 22 10\" aria-hidden=\"true\">\(mark)</svg>"
                + "\(DocumentPage.escaped(name))</span>"
        }
        return "<div class=\"key\">\(names.joined())</div>"
    }

    private static func drawing(_ shown: Shown) -> String {
        let all = shown.rows.flatMap { $0 }
        // A bar's length is its number, so bars always start at nothing. A
        // line does too, unless what it tells would be flattened by that.
        let scale = ChartScale(all, fromZero: shown.isBars)
        let left = (scale.steps.map { Double(number($0).count) }.max() ?? 1) * letter + 12
        let place = Place(left: left, scale: scale, count: shown.names.count)
        let marks = shown.isBars ? bars(shown, place) : lines(shown, place)
        return "<svg viewBox=\"0 0 \(Int(width)) \(Int(height))\" role=\"img\" "
            + "aria-label=\"\(DocumentPage.escaped(told(shown)))\">"
            + grid(place) + marks + under(shown.names, place) + "</svg>"
    }

    /// Where a number and a name stand in the drawing.
    private struct Place {
        let left: Double
        let scale: ChartScale
        let count: Int

        var band: Double { (width - left) / Double(count) }
        func across(_ at: Int) -> Double { left + (Double(at) + 0.5) * band }
        func down(_ value: Double) -> Double {
            let part = (value - scale.low) / (scale.high - scale.low)
            return height - bottom - part * (height - bottom - top)
        }
    }

    private static func grid(_ place: Place) -> String {
        place.scale.steps.map { step in
            let y = place.down(step)
            return "<path class=\"grid\" d=\"M\(short(place.left)) \(short(y))H\(Int(width))\"/>"
                + "<text x=\"\(short(place.left - 10))\" y=\"\(short(y + 4))\" "
                + "text-anchor=\"end\">\(number(step))</text>"
        }.joined()
    }

    /// The names along the bottom: all of them, or every few when they
    /// wouldn't fit side by side.
    private static func under(_ names: [String], _ place: Place) -> String {
        let most = 16
        let longest = min(names.map(\.count).max() ?? 1, most)
        let every = Int(((Double(longest) * letter + 10) / place.band).rounded(.up))
        return names.enumerated().filter { $0.offset % every == 0 }.map { at, name in
            let short = name.count > most ? name.prefix(most - 1) + "…" : name[...]
            return "<text x=\"\(Self.short(place.across(at)))\" y=\"\(Int(height) - 6)\" "
                + "text-anchor=\"middle\">\(DocumentPage.escaped(String(short)))</text>"
        }.joined()
    }

    private static func bars(_ shown: Shown, _ place: Place) -> String {
        let count = Double(shown.series.count)
        let wide = min(widestBar, max(1, (place.band * 0.8 - gap * (count - 1)) / count))
        let group = wide * count + gap * (count - 1)
        // A number stands on its bar where every one has the room.
        let widest = Double(shown.rows.flatMap { $0 }.map { number($0).count }.max() ?? 1) * letter
        let hasRoom = widest <= (count == 1 ? place.band - 4 : wide + gap)
        return shown.rows.enumerated().map { at, row in
            row.enumerated().map { which, value in
                let x = place.across(at) - group / 2 + Double(which) * (wide + gap)
                let label =
                    hasRoom
                    ? "<text class=\"value\" x=\"\(short(x + wide / 2))\" "
                        + "y=\"\(short(place.down(value) + (value < 0 ? 15 : -6)))\" "
                        + "text-anchor=\"middle\">\(number(value))</text>" : ""
                return "<path class=\"bar s\(which)\" d=\"\(bar(x, wide, value, place))\">"
                    + "<title>\(hint(shown, at, which))</title></path>\(label)"
            }.joined()
        }.joined()
    }

    /// A bar from nothing to its number, round at the number's end.
    private static func bar(_ x: Double, _ wide: Double, _ value: Double, _ place: Place)
        -> String
    {
        let zero = place.down(0)
        let end = place.down(value)
        let round = min(4, wide / 2, abs(zero - end))
        let back = end < zero ? round : -round
        return "M\(short(x)) \(short(zero))V\(short(end + back))"
            + "Q\(short(x)) \(short(end)) \(short(x + round)) \(short(end))"
            + "H\(short(x + wide - round))"
            + "Q\(short(x + wide)) \(short(end)) \(short(x + wide)) \(short(end + back))"
            + "V\(short(zero))Z"
    }

    private static func lines(_ shown: Shown, _ place: Place) -> String {
        shown.series.indices.map { which in
            let points = shown.rows.enumerated().map { at, row in
                (x: place.across(at), y: place.down(row[which]))
            }
            let path = points.map { "\(short($0.x)) \(short($0.y))" }.joined(separator: "L")
            let dots = points.enumerated().map { at, point in
                "<circle class=\"dot s\(which)\" cx=\"\(short(point.x))\" "
                    + "cy=\"\(short(point.y))\" r=\"4.5\"><title>\(hint(shown, at, which))</title>"
                    + "</circle>"
            }
            // One line's last number is named. Those of several could meet.
            let last =
                shown.series.count == 1
                ? "<text class=\"value\" x=\"\(short(points[points.count - 1].x))\" "
                    + "y=\"\(short(points[points.count - 1].y - 10))\" text-anchor=\"middle\">"
                    + "\(number(shown.rows[shown.rows.count - 1][which]))</text>" : ""
            return "<path class=\"line s\(which)\" d=\"M\(path)\"/>\(dots.joined())\(last)"
        }.joined()
    }

    private static func hint(_ shown: Shown, _ at: Int, _ which: Int) -> String {
        let name =
            shown.series.count > 1 ? "\(shown.names[at]), \(shown.series[which])" : shown.names[at]
        return DocumentPage.escaped("\(name): \(number(shown.rows[at][which]))")
    }

    /// The whole chart in words, for a reader that can't see it.
    private static func told(_ shown: Shown) -> String {
        let rows = zip(shown.names, shown.rows).map { name, row in
            let values = zip(shown.series, row).map { series, value in
                shown.series.count > 1 ? "\(series) \(number(value))" : number(value)
            }
            return "\(name): \(values.joined(separator: ", "))"
        }
        let title = shown.title.isEmpty ? "" : shown.title + ". "
        return title + rows.joined(separator: ". ")
    }

    /// A number as it is read, with commas and no more places than it has.
    static func number(_ value: Double) -> String {
        guard value.magnitude < 1e15 else { return "\(value)" }
        let text = String(format: "%.6f", value.magnitude)
        let parts = text.split(separator: ".")
        var whole = ""
        for (at, digit) in parts[0].reversed().enumerated() {
            if at > 0, at % 3 == 0 { whole.append(",") }
            whole.append(digit)
        }
        var places = parts[1]
        while places.last == "0" { places.removeLast() }
        let shown = String(whole.reversed()) + (places.isEmpty ? "" : "." + places)
        return (value < 0 && shown != "0" ? "−" : "") + shown
    }

    private static func short(_ value: Double) -> String {
        let tenths = (value * 10).rounded() / 10
        return tenths == tenths.rounded() ? "\(Int(tenths))" : "\(tenths)"
    }
}

/// The round numbers a chart's lines stand at.
struct ChartScale {
    let low: Double
    let high: Double
    let steps: [Double]

    /// Three to six steps that hold every value.
    init(_ values: [Double], fromZero: Bool) {
        var least = values.min() ?? 0
        var most = values.max() ?? 1
        // Where the values lie close together far from nothing, a line from
        // nothing would show none of what they do.
        if fromZero || least > 0 && least < most * 0.7 { least = min(least, 0) }
        if fromZero || most < 0 { most = max(most, 0) }
        if most <= least { most = least + max(abs(least) * 0.1, 1) }
        let rough = (most - least) / 4
        let size = pow(10, floor(log10(rough)))
        let step = [1, 2, 2.5, 5, 10].map { $0 * size }.first { $0 >= rough } ?? rough
        let first = (least / step).rounded(.down)
        let last = (most / step).rounded(.up)
        // Each is worked out from a whole number, so none ends in 0.30000004.
        steps = stride(from: first, through: last, by: 1).map { $0 * step }
        low = first * step
        high = last * step
    }
}
