// What the owner writes in place of the words of an open question, before
// their yes: a new value for an argument, or another account to do it in. The
// service says which can be changed, and checks what was written. Until the
// yes nothing here leaves the app.

import Foundation
import LinkRecords
import Observation

/// An argument the owner may write themselves.
public struct EditField: Sendable, Equatable, Identifiable {
    /// The argument's name in the call.
    public let name: String
    /// How a value is written.
    public let form: ArgumentForm
    /// Its value as the question has it, written in that form.
    let asked: String

    /// The name tells the fields of one change apart.
    public var id: String { name }

    /// Whether it takes several lines: a text that has some or is long, such
    /// as an email's words, and a list with a value on each line.
    public var isTall: Bool {
        form == .lines
            || form == .text && (asked.contains("\n") || asked.count > 60 || name == "body")
    }
}

/// What the owner made of one question: what they wrote, picked and left out.
@MainActor @Observable public final class QuestionEdits {
    /// Whether the fields are open for writing.
    public private(set) var isOpen = false
    /// The new values, by the step and the argument's name.
    private var written: [ItemId: [String: String]] = [:]
    /// The accounts picked in place of the question's, by the step.
    private var picked: [ItemId: AskedAccount] = [:]

    /// The changes of several that the owner left out.
    private var leftOut: Set<ItemId> = []

    init() {}

    /// Opens the fields.
    func open() {
        isOpen = true
    }

    /// Drops all the owner wrote and picked.
    func cancel() {
        isOpen = false
        written = [:]
        picked = [:]
    }

    /// Drops what the owner left out as well, since the question is another now.
    func drop() {
        cancel()
        leftOut = []
    }

    /// Whether a change is left out of the yes.
    public func isLeftOut(_ step: ItemId) -> Bool { leftOut.contains(step) }

    /// The owner left a change out, or took it in again.
    func leaveOut(_ isOut: Bool, _ step: ItemId) {
        if isOut { leftOut.insert(step) } else { leftOut.remove(step) }
    }

    /// The value of a field as it stands: the owner's, or the question's.
    public func value(of field: EditField, in step: ItemId) -> String {
        written[step]?[field.name] ?? field.asked
    }

    /// The owner wrote a field's value.
    public func write(_ text: String, in field: EditField, of step: ItemId) {
        written[step, default: [:]][field.name] = text == field.asked ? nil : text
    }

    /// Whether the owner began to write, or picked another account.
    public var isTouched: Bool { isOpen || !picked.isEmpty }

    /// What the owner wrote in a field, as the question has a value, or nil when
    /// they left it as it was.
    func written(in field: EditField, of step: ItemId) -> MarkedText? {
        guard let text = written[step]?[field.name] else { return nil }
        return MarkedText(
            text: field.form == .lines ? listed(text) : text, source: .you, unseen: [], cut: false)
    }

    /// The account picked for a change, or nil when it is still the question's.
    public func account(of step: ItemId) -> AskedAccount? {
        picked[step]
    }

    /// The owner picked an account for a change. Nil goes back to the question's.
    func pick(_ account: AskedAccount?, for step: ItemId) {
        picked[step] = account
    }

    /// What was changed, as the service takes it. Empty when nothing was.
    func changes(of steps: [ItemId]) -> [CallChanges] {
        steps.compactMap { step in
            // The service takes no words for a change that is not to be made.
            if leftOut.contains(step) {
                return CallChanges(step: step, arguments: [], leaveOut: true)
            }
            let texts = (written[step] ?? [:]).sorted { $0.key < $1.key }
            let account = picked[step]?.id
            guard !texts.isEmpty || account != nil else { return nil }
            return CallChanges(
                step: step, arguments: texts.map { ChangedArgument(name: $0.key, text: $0.value) },
                account: account)
        }
    }
}

extension Question {
    /// How one of the question's changes may be changed, if it may.
    func changeable(_ step: ItemId) -> ChangeableCall? {
        mayChange?.first { $0.step == step }
    }
}

extension QuestionCard {
    /// An argument's value as the card shows it: a list with a line for each text,
    /// where the service says that it is one, a file by its name and size, a page by
    /// its words, and any other just as it came.
    public func shown(_ argument: Argument, in change: AskedChange) -> MarkedText {
        if change.label == folderAskedLabel, argument.name == "access",
            case .words(let words) = SetPermissionsWords.access.shown(
                FolderAccess(rawValue: argument.value.text))
        {
            // In the words of the card's buttons.
            return MarkedText(text: words.text, source: .harness, unseen: [], cut: false)
        }
        guard argument.value.unseen.isEmpty,
            let field = fields(of: change).first(where: { $0.name == argument.name }),
            field.form == .lines
        else { return inPlainWords(argument.value) }
        return MarkedText(
            text: field.asked, source: argument.value.source, unseen: [], cut: false)
    }
}

extension AskedChange {
    /// The fields the owner may write in, in the order of the arguments. A cut
    /// value has none, since what is not on the card would be lost.
    func fields(_ may: ChangeableCall?) -> [EditField] {
        let forms = Dictionary(
            (may?.arguments ?? []).map { ($0.name, $0.form) }, uniquingKeysWith: { one, _ in one })
        return arguments.compactMap { argument in
            guard let form = forms[argument.name], !argument.value.cut,
                let asked = writtenOut(argument.value.text, in: form)
            else { return nil }
            return EditField(name: argument.name, form: form, asked: asked)
        }
    }
}

/// The lines of a list as the question has one: its JSON, with no empty line.
private func listed(_ lines: String) -> String {
    let each = lines.split(separator: "\n").map { $0.trimmingCharacters(in: .whitespaces) }
    let encoder = JSONEncoder()
    encoder.outputFormatting = .withoutEscapingSlashes
    let data = try? encoder.encode(each.filter { !$0.isEmpty })
    return data.map { String(decoding: $0, as: UTF8.self) } ?? lines
}

/// A file or a page in plain words, and any other value just as it came.
private func inPlainWords(_ value: MarkedText) -> MarkedText {
    guard let text = value.inPlainWords else { return value }
    return MarkedText(text: text, source: value.source, unseen: [], cut: false)
}

/// The value as its form is written. The question has a list as its JSON, and
/// the form has a line for each text. Nil for a form this app does not know.
private func writtenOut(_ value: String, in form: ArgumentForm) -> String? {
    switch form {
    case .text, .number, .yesNo: return value
    case .lines:
        let list = try? JSONDecoder().decode([String].self, from: Data(value.utf8))
        // One that holds a line break would read as two.
        guard let list, !list.contains(where: { $0.contains(where: \.isNewline) }) else {
            return nil
        }
        return list.joined(separator: "\n")
    default: return nil
    }
}
