// What one line of a reply is, read from its first characters: blank, a
// fence, a heading, a rule, a quote, an item of a list, or text. And the
// cells of a table's line. Each reads its line once, from the left.

/// The shape of one line, with the rest of the line after its mark.
enum LineShape {
    case blank
    /// A fence, with what follows its marks, such as a language's name.
    case fence(info: ArraySlice<TextUnit>)
    case heading(size: Int, ArraySlice<TextUnit>)
    case rule
    case quoted(ArraySlice<TextUnit>)
    case listItem(level: Int, marker: ListMarker, ArraySlice<TextUnit>)
    /// An item of a list deeper than the levels that are read: drawn plain.
    case tooDeep
    case text

    init(_ line: ArraySlice<TextUnit>, steps: ParserSteps) {
        steps.count += line.count
        let indent = leadingSpaces(line)
        let body = line.dropFirst(indent.units)
        if body.isEmpty {
            self = .blank
        } else if indent.columns > 3 {
            self = itemOfAList(body, columns: indent.columns) ?? .text
        } else {
            self = marked(body) ?? itemOfAList(body, columns: indent.columns) ?? .text
        }
    }
}

/// How many units of spaces and tabs the line starts with, and how many
/// columns they take, a tab taking four.
private func leadingSpaces(_ line: ArraySlice<TextUnit>) -> (units: Int, columns: Int) {
    var units = 0
    var columns = 0
    for unit in line {
        if unit == .scalar(" ") {
            columns += 1
        } else if unit == .scalar("\t") {
            columns += 4
        } else {
            break
        }
        units += 1
    }
    return (units, columns)
}

/// A fence, a heading, a rule or a quote, from the line's start.
private func marked(_ body: ArraySlice<TextUnit>) -> LineShape? {
    if let mark = fenceMark(body) { return .fence(info: body.drop { $0 == .scalar(mark) }) }
    if isRule(body) { return .rule }
    if body.first == .scalar(">") {
        let rest = body.dropFirst()
        return .quoted(rest.first == .scalar(" ") ? rest.dropFirst() : rest)
    }
    let hashes = body.prefix { $0 == .scalar("#") }.count
    if (1...6).contains(hashes) {
        let rest = body.dropFirst(hashes)
        if rest.isEmpty || rest.first == .scalar(" ") {
            return .heading(size: min(hashes, 3), rest.drop { $0 == .scalar(" ") })
        }
    }
    return nil
}

/// The mark of a fence, three or more backticks or tildes, when the line
/// starts with one.
private func fenceMark(_ body: ArraySlice<TextUnit>) -> Unicode.Scalar? {
    let marks: [Unicode.Scalar] = ["`", "~"]
    let start = body.prefix(3)
    return marks.first { mark in start.count == 3 && start.allSatisfy { $0 == .scalar(mark) } }
}

/// Three or more of one of `-`, `*` or `_`, with spaces between and
/// nothing else.
private func isRule(_ body: ArraySlice<TextUnit>) -> Bool {
    guard case .scalar(let mark) = body.first, "-*_".unicodeScalars.contains(mark) else {
        return false
    }
    var count = 0
    for unit in body {
        if unit == .scalar(mark) {
            count += 1
        } else if unit != .scalar(" ") {
            return false
        }
    }
    return count >= 3
}

/// An item of a list: `-`, `*` or `+`, or one to nine digits with `.` or
/// `)`, then a space. Each two columns of indent go one level deeper. A
/// bullet's item that starts with `[ ]` or `[x]` and a space is a task.
private func itemOfAList(_ body: ArraySlice<TextUnit>, columns: Int) -> LineShape? {
    let level = columns / 2 + 1
    let marker: ListMarker
    var rest: ArraySlice<TextUnit>
    if case .scalar(let mark) = body.first, "-*+".unicodeScalars.contains(mark) {
        marker = .bullet
        rest = body.dropFirst()
    } else {
        let digits = body.prefix(while: isDigit)
        guard (1...9).contains(digits.count), let after = body.dropFirst(digits.count).first,
            after == .scalar(".") || after == .scalar(")")
        else { return nil }
        marker = .number(digitText(digits))
        rest = body.dropFirst(digits.count + 1)
    }
    guard rest.first == .scalar(" ") else { return nil }
    rest = rest.dropFirst()
    if marker == .bullet, let done = taskBox(rest) {
        return level > Limits.formattedLevels
            ? .tooDeep : .listItem(level: level, marker: .task(done: done), rest.dropFirst(4))
    }
    return level > Limits.formattedLevels ? .tooDeep : .listItem(level: level, marker: marker, rest)
}

/// Whether a task's box, `[ ]` or `[x]` and a space, is ticked, or nil when
/// the words start with none.
private func taskBox(_ words: ArraySlice<TextUnit>) -> Bool? {
    let box = Array(words.prefix(4))
    guard box.count == 4, box[0] == .scalar("["), box[2] == .scalar("]"), box[3] == .scalar(" ")
    else { return nil }
    switch box[1] {
    case .scalar(" "): return false
    case .scalar("x"), .scalar("X"): return true
    default: return nil
    }
}

private func isDigit(_ unit: TextUnit) -> Bool {
    guard case .scalar(let scalar) = unit else { return false }
    return ("0"..."9").contains(scalar)
}

private func digitText(_ digits: ArraySlice<TextUnit>) -> String {
    var text = String.UnicodeScalarView()
    for case .scalar(let scalar) in digits { text.append(scalar) }
    return String(text)
}

/// Whether the line holds a bar, the mark of a table's line.
func holdsBar(_ line: ArraySlice<TextUnit>, steps: ParserSteps) -> Bool {
    steps.count += line.count
    return line.contains(.scalar("|"))
}

/// The cells of a table's line: cut at each bar, with a bar at either end
/// dropped and the spaces around each cell trimmed.
func cells(of line: ArraySlice<TextUnit>, steps: ParserSteps) -> [ArraySlice<TextUnit>] {
    steps.count += line.count
    var inside = trimmed(line)
    if inside.first == .scalar("|") { inside = inside.dropFirst() }
    if inside.last == .scalar("|") { inside = inside.dropLast() }
    return inside.split(separator: .scalar("|"), omittingEmptySubsequences: false).map(trimmed)
}

/// How many cells a table's line of dashes has, or nil when the line is not
/// one: it holds a bar, and each cell is dashes with a colon at either end
/// or none.
func separatorColumns(_ line: ArraySlice<TextUnit>, steps: ParserSteps) -> Int? {
    guard holdsBar(line, steps: steps) else { return nil }
    let parts = cells(of: line, steps: steps)
    for part in parts {
        var dashes = part
        if dashes.first == .scalar(":") { dashes = dashes.dropFirst() }
        if dashes.last == .scalar(":") { dashes = dashes.dropLast() }
        guard !dashes.isEmpty, dashes.allSatisfy({ $0 == .scalar("-") }) else { return nil }
    }
    return parts.count
}

private func trimmed(_ units: ArraySlice<TextUnit>) -> ArraySlice<TextUnit> {
    let isSpace = { (unit: TextUnit) in unit == .scalar(" ") || unit == .scalar("\t") }
    guard let first = units.firstIndex(where: { !isSpace($0) }),
        let last = units.lastIndex(where: { !isSpace($0) })
    else { return units[units.startIndex..<units.startIndex] }
    return units[first...last]
}
