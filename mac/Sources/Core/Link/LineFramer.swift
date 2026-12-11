// Cuts the bytes a connection gives into lines. A line can come in pieces and
// several can come at once, and the core alone decides how long one may be.

/// Bytes in, whole lines out.
public struct LineFramer: Sendable {
    /// The most bytes a line may hold, not counting its line feed. It starts
    /// at the limit before `link.hello` is answered, and the link client
    /// sets the hello's `frame_bytes` after.
    public var lineLimit: Int
    private var held: [UInt8] = []

    /// Makes a framer that holds nothing yet.
    public init(lineLimit: Int = Limits.lineBytesBeforeHello) {
        self.lineLimit = lineLimit
    }

    /// Takes the next bytes, and gives every line they end, in order, each
    /// without its line feed. A line longer than the limit, ended or not yet,
    /// gives `.tooLong`, and the connection must end: what follows it cannot
    /// be told apart from it.
    public mutating func take(_ bytes: [UInt8]) -> Framed {
        held += bytes
        var lines: [[UInt8]] = []
        var start = held.startIndex
        while let end = held[start...].firstIndex(of: lineFeed) {
            guard end - start <= lineLimit else { return .tooLong }
            lines.append(Array(held[start..<end]))
            start = end + 1
        }
        held.removeSubrange(..<start)
        return held.count > lineLimit ? .tooLong : .lines(lines)
    }
}

/// What the framer made of the bytes it took.
public enum Framed: Sendable, Equatable {
    /// The lines the bytes ended, perhaps none.
    case lines([[UInt8]])
    /// A line passed the limit.
    case tooLong
}

private let lineFeed: UInt8 = 10
