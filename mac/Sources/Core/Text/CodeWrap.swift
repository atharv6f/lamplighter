// Where a long line of code continues when it wraps: past the line's own
// indentation by one step, so its later rows never start at a shallower
// level, which in Python reads as another block.

/// The column a wrapped line's later rows start at: the line's own leading
/// columns, a tab reaching the next stop of four, then four more.
public func codeWrapColumn(_ line: Substring) -> Int {
    var columns = 0
    for character in line {
        if character == " " {
            columns += 1
        } else if character == "\t" {
            columns = (columns / 4 + 1) * 4
        } else {
            break
        }
    }
    return columns + 4
}
