// The words of a review's start line. The service writes a review's first
// message in square brackets, "[Review pull request #42 of site-tools.]",
// so the terminal and the phone show it apart from anything the owner
// typed. The app already draws it apart, as a quiet line with a dot, so the
// brackets are left out there.

import LinkRecords

/// The review's first message without the brackets around it, when it is
/// the harness's and has them; otherwise as it is.
public func questionsReviewStart(_ message: MarkedText) -> MarkedText {
    let scalars = Array(message.text.unicodeScalars)
    guard message.source == .harness, scalars.count >= 2, scalars.first == "[",
        scalars.last == "]"
    else { return message }
    var kept = Array(repeating: true, count: scalars.count)
    kept[0] = false
    kept[scalars.count - 1] = false
    return keeping(kept, of: message)
}
