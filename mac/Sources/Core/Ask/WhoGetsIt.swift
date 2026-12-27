// Who gets what a question would send, so that the card can say it in large
// letters. An owner can touch the key faster than they read a card, and a wrong
// recipient is what a send cannot take back.

import Foundation
import LinkRecords

/// The people or the channel the changes of a question go to.
public struct WhoGetsIt: Sendable, Equatable {
    /// The first of them, each as the call names it.
    public let names: [MarkedText]
    /// How many more there are. They stand in the box with every other field.
    public let more: Int

    /// More lines than this would push the answers out of sight.
    private static let mostNames = 3

    /// Nil when no field of the changes says who gets them.
    init?(_ changes: [AskedChange]) {
        var all: [MarkedText] = []
        for argument in changes.flatMap(\.arguments) where saysWhoGetsIt(argument.name) {
            for name in eachName(in: argument.value) where !all.contains(name) {
                all.append(name)
            }
        }
        guard !all.isEmpty else { return nil }
        names = Array(all.prefix(Self.mostNames))
        more = all.count - names.count
    }
}

extension QuestionCard {
    /// Who gets what the yes would send. Nil when nobody else would see it, such
    /// as a draft with an address in it, and when the fields do not say.
    public var whoGetsIt: WhoGetsIt? {
        switch question.whyStrong {
        case .othersSee, .outsideText: WhoGetsIt(changes)
        default: nil
        }
    }
}

/// Whether a field of this name holds people or a channel. The service finds the
/// people a change writes to by the same names.
private func saysWhoGetsIt(_ field: String) -> Bool {
    let field = field.lowercased()
    return ["to", "cc", "bcc", "channel", "channel_id"].contains(field)
        || ["attendee", "guest", "recipient"].contains { field.contains($0) }
}

/// The names in a field, one by one when it holds a list. A value that is cut,
/// or that hides characters, is given just as it came: read as a list, it would
/// lose the marks that show what is hidden.
private func eachName(in value: MarkedText) -> [MarkedText] {
    guard !value.text.isEmpty, value.text != "[]" else { return [] }
    guard !value.cut, value.unseen.isEmpty, !value.text.contains("\\"),
        let names = listed(in: Data(value.text.utf8))
    else { return [value] }
    return names.map { MarkedText(text: $0, source: value.source, unseen: [], cut: false) }
}

/// A list of addresses, or of guests as a calendar names them.
private func listed(in value: Data) -> [String]? {
    struct Guest: Decodable { let email: String }
    let reader = JSONDecoder()
    return (try? reader.decode([String].self, from: value))
        ?? (try? reader.decode([Guest].self, from: value))?.map(\.email)
}
