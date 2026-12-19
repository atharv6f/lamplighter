// The one line of reason the Mac's prompt for Touch ID or a signature shows,
// inside a sentence macOS writes around it. Text from the model or from
// outside never reaches it.
//
// macOS writes the sentence as "<app> is trying to <line>." (seen on the
// owner's Mac: "Lamplighter Trial is trying to Trial copy: Push this change
// to site-tools?."). So the line is shaped to finish that sentence: a first
// capital that only starts the sentence is made small, the line's own end
// marks are dropped, and the trial copy's mark goes at the end.

import Foundation
import LinkRecords
import Words

/// Builds the prompt's line from `text` when its source is the harness, and
/// from the app's own words for the call otherwise. Line breaks become
/// spaces, unseen characters are spelled out by their names, the line reads
/// on from "is trying to", and it is cut to its limit with a mark. On the
/// trial copy it ends "(trial copy)", which the cut never takes.
public func reasonLine(_ text: MarkedText?, otherwise: AppWords, source: LinkRole) -> String {
    let words = text.flatMap { $0.source == .harness ? spelledOut($0) : nil } ?? otherwise.text
    let oneLine = String(
        words.map { $0.unicodeScalars.contains(where: isLineBreak) ? " " : $0 })
    let ending = source == .trial ? " (trial copy)" : ""
    let room = Limits.promptReasonCharacters - ending.count
    let phrase = readingOn(oneLine)
    guard phrase.count > room else { return phrase + ending }
    return String(phrase.prefix(room - 1)) + "…" + ending
}

/// The line as words that finish "is trying to": the end marks dropped,
/// since macOS adds its own full stop, and a first word that is only
/// capitalised to start a sentence made small. A word whose second letter is
/// a capital too, such as "SSH", or that is one letter, such as "I", keeps
/// its capital.
private func readingOn(_ line: String) -> String {
    var phrase = Substring(line.trimmingCharacters(in: .whitespaces))
    while let last = phrase.last, ".?!".contains(last) {
        phrase = phrase.dropLast()
    }
    guard let first = phrase.first, first.isUppercase,
        let second = phrase.dropFirst().first, second.isLowercase
    else { return String(phrase) }
    return first.lowercased() + phrase.dropFirst()
}

private func isLineBreak(_ scalar: Unicode.Scalar) -> Bool {
    ["\n", "\r", "\u{0B}", "\u{0C}", "\u{85}", "\u{2028}", "\u{2029}"].contains(scalar)
}

/// The text with each range of unseen characters replaced by its name in
/// brackets.
private func spelledOut(_ text: MarkedText) -> String {
    pieces(of: text).map {
        switch $0 {
        case .shown(let characters), .outsideASCII(let characters): characters
        case .unseen(let name): "[\(name)]"
        }
    }.joined()
}
