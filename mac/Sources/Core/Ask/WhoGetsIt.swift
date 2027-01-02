// Who gets what a question would send: for the line of a yes that waits to be
// sent, and for a channel's row on the card, which has only the channel's id.

import Foundation
import LinkRecords
import Words

/// The people and channels that the changes of a question go to, for the changes
/// that somebody else would see.
public struct WhoGetsIt: Sendable, Equatable {
    /// One of them, as the call names it.
    public struct Name: Sendable, Equatable {
        /// The name, with its marks. The id itself for a channel with no name here.
        public let text: MarkedText
        /// The id of the channel, for a send to one. Two channels can share a name.
        let channel: String?
        /// What stands under a channel's id, which does not tell the owner which
        /// channel it is. Nil beside a name.
        public let note: AppWords?
    }

    /// The first of them. Those a change is for stand before those who get a copy.
    public let names: [Name]
    /// How many more there are. They stand in the box with every other field.
    public let more: Int
    /// Whether others would also see something whose fields do not say who, or
    /// say it at too great a length.
    public let leavesSomeOut: Bool

    private static let mostNames = 3
    /// The longest that is still a name.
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
            for (change, argument) in seen.flatMap({ change in
                change.arguments.map { (change, $0) }
            }) where argument.name.lowercased() == field {
                for given in eachName(in: argument) {
                    let name = given.named(by: change.goesTo)
                    guard !found.contains(name) else { continue }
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

extension WhoGetsIt.Name {
    /// The channel by its name, when the service read the name of this very id. The
    /// owner may have written another, and a name must never stand for that one.
    fileprivate func named(by place: GoesTo?) -> Self {
        guard let channel, let place, place.id == channel else { return self }
        guard let name = place.name else { return self }
        return Self(text: name, channel: channel, note: nil)
    }
}

extension WhoGetsIt {
    /// The channel in an argument that holds a channel's id, by its name where that
    /// was read. Nil for any other argument.
    static func channel(_ argument: Argument, of change: AskedChange) -> Name? {
        guard argument.name.lowercased() == channelIDField, !argument.value.cut else { return nil }
        return name(argument.value, isID: true).named(by: change.goesTo)
    }

    /// Who gets it, when that is one and nobody else sees any of it.
    var onlyName: MarkedText? {
        names.count == 1 && more == 0 && !leavesSomeOut ? names[0].text : nil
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
let fieldsThatName = [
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
    guard let names = listed(in: value) else { return [name(value, isID: isID)] }
    return names.filter { !$0.isEmpty }.map {
        name(MarkedText(text: $0, source: value.source, unseen: [], cut: false), isID: isID)
    }
}

private func name(_ text: MarkedText, isID: Bool) -> WhoGetsIt.Name {
    WhoGetsIt.Name(
        text: text, channel: isID ? text.text : nil,
        note: isID ? QuestionWords.onlyChannelID : nil)
}

/// A list of addresses, or of guests as a calendar names them.
private func listed(in value: MarkedText) -> [String]? {
    struct Guest: Decodable { let email: String }
    return list(of: String.self, in: value) ?? list(of: Guest.self, in: value)?.map(\.email)
}

/// The value as a list. Nil for one that is cut or hides characters.
private func list<Entry: Decodable>(of entry: Entry.Type, in value: MarkedText) -> [Entry]? {
    guard !value.cut, value.unseen.isEmpty, !value.text.contains("\\") else { return nil }
    return try? JSONDecoder().decode([Entry].self, from: Data(value.text.utf8))
}

extension Argument {
    /// The argument as the owner reads it, where its value is a list of addresses,
    /// a file or one page of plain words. Any other stays just as it was sent, a
    /// calendar's guests too: each of those may have more to it than an address.
    var asRead: Argument {
        guard let text = addressesOnLines ?? value.inPlainWords else { return self }
        return Argument(
            name: name,
            value: MarkedText(text: text, source: value.source, unseen: [], cut: false))
    }

    private var addressesOnLines: String? {
        guard fieldsThatName.contains(name.lowercased()) else { return nil }
        return list(of: String.self, in: value)?.joined(separator: "\n")
    }
}
