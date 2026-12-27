// The values a step's arguments may take. Each argument is one item of the
// argument list, never part of a string a shell reads, and a value that does
// not fit its kind runs nothing.

import Foundation

/// A value for one argument of a step.
public enum StepArgument: Sendable, Equatable {
    /// A name, with the app's own list it was taken from: one of the
    /// contract's secret names, a connector `connector.list` gave, a model a
    /// list gave.
    case name(String, from: [String])
    /// A web site's host, with the hosts `site.list` gave.
    case host(String, from: [String])
    /// The address of an account, as the owner typed it. The command says
    /// what is wrong with one no key may go to.
    case address(String)
    /// A time zone's name.
    case zone(String)
    /// One of the words the step lists.
    case choice(String)
    /// A path the app built in this run.
    case appPath(AppMadePath)
    /// The full path of a file the owner picked in the Mac's own file panel.
    case pickedFile(String)
    /// A model's label for launchd.
    case launchdLabel(String)
}

/// A path the app itself built in this run, such as the reader's socket.
/// Only the core can make one, so a path from the link, the settings or the
/// owner can never reach a command as one.
public struct AppMadePath: Sendable, Equatable {
    let path: String

    init(_ path: String) {
        self.path = path
    }
}

/// What the step runner needs to turn an argument into its word.
struct ArgumentContext {
    /// The owner's user number, for a launchd target.
    let userNumber: Int
}

extension StepArgument {
    /// The argument's word for a slot of this kind, or nil when the value
    /// does not fit it.
    func word(as kind: ArgumentKind, in context: ArgumentContext) -> String? {
        switch (self, kind) {
        case (.name(let name, let list), .name):
            fitsName(name) && list.contains(name) ? name : nil
        case (.host(let host, let list), .host):
            fitsHost(host) && list.contains(host) ? host : nil
        case (.address(let address), .address):
            fitsAddress(address) ? address : nil
        case (.zone(let zone), .zone):
            TimeZone.knownTimeZoneIdentifiers.contains(zone) ? zone : nil
        case (.choice(let word), .choice(let words)):
            words.contains(word) ? word : nil
        case (.appPath(let made), .appPath):
            made.path
        case (.pickedFile(let path), .pickedFile):
            fitsPath(path) ? path : nil
        case (.launchdLabel(let label), .launchdTarget):
            fitsName(label) ? "gui/\(context.userNumber)/\(label)" : nil
        default:
            nil
        }
    }
}

/// 1 to 64 of letters, digits, dot, dash, underscore and colon, not first a
/// dash, which a command would read as an option.
private func fitsName(_ name: String) -> Bool {
    Limits.commandNameCharacters.contains(name.count) && !name.hasPrefix("-")
        && name.unicodeScalars.allSatisfy { nameCharacters.contains($0) }
}

/// At most 253 of lower-case letters, digits, dot and dash, not first a dash
/// or a dot.
private func fitsHost(_ host: String) -> Bool {
    (1...Limits.commandHostCharacters).contains(host.count) && !host.hasPrefix("-")
        && !host.hasPrefix(".")
        && host.unicodeScalars.allSatisfy { hostCharacters.contains($0) }
}

/// At most 300 characters that show, with no space, not first a dash.
private func fitsAddress(_ address: String) -> Bool {
    (1...Limits.commandAddressCharacters).contains(address.count) && !address.hasPrefix("-")
        && address.unicodeScalars.allSatisfy { $0.value > 0x20 && $0.value < 0x7F }
}

/// A full path, which can never be read as an option, of at most as many
/// bytes as macOS takes. It may hold any character but the one that ends a
/// C string.
private func fitsPath(_ path: String) -> Bool {
    path.hasPrefix("/") && path.utf8.count < Limits.commandPathBytes && !path.contains("\0")
}

private let lowerCase = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyz")
private let digits = CharacterSet(charactersIn: "0123456789")
private let nameCharacters = lowerCase.union(
    CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
).union(digits).union(CharacterSet(charactersIn: ".-_:"))
private let hostCharacters = lowerCase.union(digits).union(CharacterSet(charactersIn: ".-"))

extension Step {
    /// The step's argument list, from the values given in order, or nil when
    /// a value does not fit its slot or there are too few or too many.
    /// The program and the working folder are not part of it.
    func argumentList(
        _ arguments: [StepArgument], checkoutFolder: String, context: ArgumentContext
    ) -> [String]? {
        guard row.counts.contains(arguments.count) else { return nil }
        var given = arguments.makeIterator()
        var list: [String] = []
        for word in row.words {
            switch word {
            case .fixed(let text):
                list.append(text)
            case .checkoutFile(let name):
                list.append(checkoutFolder + "/" + name)
            case .argument(let kind):
                guard let value = given.next()?.word(as: kind, in: context) else { return nil }
                list.append(value)
            case .option(let name, let kind):
                guard let last = given.next() else { continue }
                guard let value = last.word(as: kind, in: context) else { return nil }
                list += [name, value]
            }
        }
        return list
    }
}
