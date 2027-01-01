// A drawing's lines, written as short text the way an SVG file writes them,
// read into plain steps. The street is drawn from these, so its shapes stay
// next to each other as text and no picture file is needed.

/// One step of a line, with every point in the drawing's own measure.
public enum SketchStep: Sendable, Equatable {
    /// Lifts the pen to a point.
    case move(SketchPoint)
    /// A straight line to a point.
    case line(SketchPoint)
    /// A curve to a point, bent toward one other.
    case bend(SketchPoint, toward: SketchPoint)
    /// A curve to a point, bent toward two others in turn.
    case curve(SketchPoint, from: SketchPoint, into: SketchPoint)
    /// A straight line back to where the pen was last put down.
    case close
}

/// A point of a drawing.
public struct SketchPoint: Sendable, Equatable {
    /// To the right.
    public let x: Double
    /// Downward.
    public let y: Double

    /// Makes a point.
    public init(_ x: Double, _ y: Double) {
        self.x = x
        self.y = y
    }
}

/// Reads a line's text. It knows the letters M, L, H, V, Q, C and Z, large for
/// a place and small for a way from the last point. Nil for any other text.
public func sketchSteps(_ text: String) -> [SketchStep]? {
    var reader = SketchReader(text: text)
    return reader.steps()
}

/// Reads one line's text, letter by letter.
private struct SketchReader {
    private var rest: Substring
    private var pen = SketchPoint(0, 0)
    private var start = SketchPoint(0, 0)

    init(text: String) {
        rest = text[...]
    }

    mutating func steps() -> [SketchStep]? {
        var steps: [SketchStep] = []
        while let letter = nextLetter() {
            // A letter stands for every group of numbers after it.
            repeat {
                guard let step = step(for: letter) else { return nil }
                steps.append(step)
            } while startsWithNumber && letter.lowercased() != "z"
        }
        return rest.isEmpty ? steps : nil
    }

    private mutating func step(for letter: Character) -> SketchStep? {
        let from = letter.isLowercase ? pen : SketchPoint(0, 0)
        switch letter.lowercased() {
        case "m":
            guard let to = point(from) else { return nil }
            start = to
            return .move(moved(to))
        case "l": return point(from).map { .line(moved($0)) }
        case "h": return number().map { .line(moved(SketchPoint(from.x + $0, pen.y))) }
        case "v": return number().map { .line(moved(SketchPoint(pen.x, from.y + $0))) }
        case "q":
            guard let toward = point(from), let to = point(from) else { return nil }
            return .bend(moved(to), toward: toward)
        case "c":
            guard let first = point(from), let second = point(from), let to = point(from)
            else { return nil }
            return .curve(moved(to), from: first, into: second)
        case "z":
            pen = start
            return .close
        default: return nil
        }
    }

    private mutating func moved(_ to: SketchPoint) -> SketchPoint {
        pen = to
        return to
    }

    private mutating func point(_ from: SketchPoint) -> SketchPoint? {
        guard let x = number(), let y = number() else { return nil }
        return SketchPoint(from.x + x, from.y + y)
    }

    private mutating func dropGaps() {
        rest = rest.drop { $0 == " " || $0 == "," }
    }

    private mutating func nextLetter() -> Character? {
        dropGaps()
        guard let first = rest.first, first.isLetter else { return nil }
        rest = rest.dropFirst()
        return first
    }

    private var startsWithNumber: Bool {
        guard let first = rest.first(where: { $0 != " " && $0 != "," }) else { return false }
        return first.isNumber || first == "-" || first == "."
    }

    /// The next number. A minus or a second dot begins a new one, as in
    /// "8-5" and "1.5.5".
    private mutating func number() -> Double? {
        dropGaps()
        var text = ""
        while let next = rest.first {
            let begins = next == "-" && text.isEmpty
            let goesOn = next.isNumber || (next == "." && !text.contains("."))
            guard begins || goesOn else { break }
            text.append(next)
            rest = rest.dropFirst()
        }
        return Double(text)
    }
}
