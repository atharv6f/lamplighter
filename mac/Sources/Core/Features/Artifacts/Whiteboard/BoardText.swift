// How wide a text on a whiteboard comes out, and where it breaks into lines.

/// Text of one size. The width is worked out from the letters and not
/// measured, so a board is laid out alike on every device. It is a little
/// wide for most typefaces, so words stay inside their box.
struct BoardText {
    let size: Double

    var lineHeight: Double { (size * 1.36).rounded() }

    func width(_ text: String) -> Double {
        text.reduce(0) { $0 + Self.share(of: $1) } * size
    }

    /// The width of a letter, as a share of the text's size.
    private static func share(of letter: Character) -> Double {
        guard let scalar = letter.unicodeScalars.first else { return 0 }
        switch scalar.value {
        case 0..<0x80:
            if "iljtfrI.,:;'|!()[] ".contains(letter) { return 0.36 }
            if "mwMW@%".contains(letter) { return 0.95 }
            return letter.isUppercase ? 0.74 : 0.58
        // Chinese, Japanese and Korean, and signs as wide, emoji among them.
        case 0x1100..<0x1200, 0x2E80..<0xA4D0, 0xAC00..<0xD7A4, 0xF900..<0xFB00,
            0xFE30..<0xFE70, 0xFF00..<0xFFE7, 0x1F000...:
            return 1.1
        // One sign that is a whole sentence.
        case 0xFDFD: return 10
        default: return 0.7
        }
    }

    /// The text in lines no wider than `most`. A word that is wider is broken.
    func lines(_ text: String, most: Double) -> [String] {
        var lines: [String] = []
        var line = ""
        for word in text.split(whereSeparator: \.isWhitespace) {
            let longer = line.isEmpty ? String(word) : line + " " + word
            if width(longer) <= most {
                line = longer
                continue
            }
            if !line.isEmpty { lines.append(line) }
            line = ""
            for letter in word {
                if !line.isEmpty, width(line + String(letter)) > most {
                    lines.append(line)
                    line = ""
                }
                line.append(letter)
            }
        }
        return lines + (line.isEmpty ? [] : [line])
    }

    /// The room lines take.
    func room(for lines: [String]) -> BoardSize {
        BoardSize(
            width: lines.map(width).max() ?? 0, height: Double(lines.count) * lineHeight)
    }
}
