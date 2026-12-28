// Who gets what a question would send, so that the card can say it in large
// letters. An owner can touch the key faster than they read a card, and a wrong
// recipient is what a send cannot take back.

import Foundation
import LinkRecords

/// The people and channels that the changes of a question go to, for the changes
/// that somebody else would see.
public struct WhoGetsIt: Sendable, Equatable {
    /// One of them, as the call names it.
    public struct Name: Sendable, Equatable {
        /// The name, with its marks.
        public let text: MarkedText
        /// Whether it is a channel's id, which does not tell the owner which
        /// channel it is.
        public let isChannelID: Bool
    }

    /// The first of them. Those a change is for stand before those who get a copy.
    public let names: [Name]
    /// How many more there are. They stand in the box with every other field.
    public let more: Int
    /// Whether others would also see something whose fields do not say who, or
    /// say it at too great a length. The card must say so: a line that is only
    /// missing would read as "nobody".
    public let leavesSomeOut: Bool

    /// More lines than this would push the answers out of sight.
    private static let mostNames = 3
    /// The longest name that takes one or two lines in large letters.
    private static let mostCharacters = 80

    /// Nil when nobody else would see any of the changes.
    init?(_ changes: [AskedChange]) {
        let seen = changes.filter(\.isSeenByOthers)
        guard !seen.isEmpty else { return nil }
        var found: [Name] = []
        var saysAll = seen.allSatisfy { change in
            change.arguments.contains { !eachName(in: $0).isEmpty }
        }
        // By what the field is for, since the service sends the fields in the
        // order of the alphabet: "cc" before "to".
        for field in fieldsThatName {
            for argument in seen.flatMap(\.arguments) where argument.name.lowercased() == field {
                for name in eachName(in: argument) where !found.contains(name) {
                    if name.text.text.count > Self.mostCharacters {
                        saysAll = false
                    } else {
                        found.append(name)
                    }
                }
            }
        }
        names = Array(found.prefix(Self.mostNames))
        more = found.count - names.count
        leavesSomeOut = !saysAll
    }
}

extension QuestionCard {
    /// Who gets what the yes would send. Nil when nobody else would see it, such
    /// as a draft with an address in it. An address the owner wrote stands in the
    /// place of the one it took over from.
    public var whoGetsIt: WhoGetsIt? { WhoGetsIt(changesAsWritten) }
}

private let channelIDField = "channel_id"

/// The fields that hold people or a channel, those a change is for first. Only
/// these: a field such as "guestPermissions" holds nobody. A field inside
/// another is not looked into, and the card then says that some are left out.
private let fieldsThatName = [
    "to", "recipient", "recipients", "channel", channelIDField, "attendee", "attendees", "guest",
    "guests", "cc", "bcc",
]

/// The names in a field, one by one when it holds a list, and none for a field
/// of another kind. A value that is cut, or that hides characters, is given just
/// as it came: read as a list, it would lose the marks that show what is hidden.
private func eachName(in argument: Argument) -> [WhoGetsIt.Name] {
    let field = argument.name.lowercased()
    let value = argument.value
    guard fieldsThatName.contains(field), !["", "null"].contains(value.text) else { return [] }
    let isID = field == channelIDField
    guard !value.cut, value.unseen.isEmpty, !value.text.contains("\\"),
        let names = listed(in: Data(value.text.utf8))
    else { return [WhoGetsIt.Name(text: value, isChannelID: isID)] }
    return names.filter { !$0.isEmpty }.map {
        WhoGetsIt.Name(
            text: MarkedText(text: $0, source: value.source, unseen: [], cut: false),
            isChannelID: isID)
    }
}

/// A list of addresses, or of guests as a calendar names them.
private func listed(in value: Data) -> [String]? {
    struct Guest: Decodable { let email: String }
    let reader = JSONDecoder()
    return (try? reader.decode([String].self, from: value))
        ?? (try? reader.decode([Guest].self, from: value))?.map(\.email)
}
