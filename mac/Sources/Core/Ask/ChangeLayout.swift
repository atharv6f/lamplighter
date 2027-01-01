// How a question's card lays out one change: who it is for, then the short
// values with their names beside them, then the long texts. A person reads an
// email in that order, and the service sends the fields in the alphabet's.

import LinkRecords
import Words

/// One value of a change on the card.
public struct LaidArgument: Sendable, Equatable, Identifiable {
    /// The place among the change's arguments, which tells them apart.
    public let id: Int
    /// The argument, as the card shows it.
    public let argument: Argument
    /// What stands under a channel's id whose name is not known.
    public let note: AppWords?
}

/// One change, in the parts the card draws.
public struct ChangeLayout: Sendable, Equatable {
    /// The people or the channel it is for.
    public let people: [LaidArgument]
    /// Values that fit on a line.
    public let short: [LaidArgument]
    /// Texts that need the card's width, and any value that is cut.
    public let long: [LaidArgument]
}

/// The longest value that is drawn beside its name.
private let mostShortCharacters = 60

extension QuestionCard {
    /// The parts of one change. Every argument is in one of them, but for the ones
    /// drawn another way and a field for people that names nobody. That field is
    /// there while the owner writes, since they may fill it.
    public func layout(of change: AskedChange) -> ChangeLayout {
        var people: [LaidArgument] = []
        var short: [LaidArgument] = []
        var long: [LaidArgument] = []
        for (index, argument) in named(in: change) {
            let isForPeople = fieldsThatName.contains(argument.name.lowercased())
            if isForPeople, argument.namesNobody, !edits.isOpen { continue }
            let laid = laidOut(argument, at: index, in: change)
            if argument.value.cut {
                long.append(laid)
            } else if isForPeople {
                people.append(laid)
            } else if isShort(argument) {
                short.append(laid)
            } else {
                long.append(laid)
            }
        }
        return ChangeLayout(
            people: people.sorted { rank($0) < rank($1) }, short: short, long: long)
    }

    /// Whether anything of a change is drawn by name, beside what the parts of the
    /// card draw. The tool is, where the app has no question of its own for it.
    public func drawsByName(_ change: AskedChange) -> Bool {
        if case .harness = change.heading { return true }
        if change.was != nil { return true }
        return change.account != nil || !change.edit.isEmpty || !named(in: change).isEmpty
    }

    private func laidOut(_ argument: Argument, at index: Int, in change: AskedChange)
        -> LaidArgument
    {
        let channel = WhoGetsIt.channel(argument, of: change)
        let shown = Argument(
            name: argument.name, value: channel?.text ?? self.shown(argument, in: change))
        return LaidArgument(
            id: index, argument: shown.asRead, note: channel?.note)
    }

    private func isShort(_ argument: Argument) -> Bool {
        let text = argument.value.text
        return argument.name != "body" && text.count <= mostShortCharacters
            && !text.contains(where: \.isNewline)
    }

    private func rank(_ laid: LaidArgument) -> Int {
        fieldsThatName.firstIndex(of: laid.argument.name.lowercased()) ?? fieldsThatName.count
    }
}

extension Argument {
    fileprivate var namesNobody: Bool { ["", "null", "[]"].contains(value.text) }
}
