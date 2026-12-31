// How pages name an app and an account of it. An account goes by the name the
// owner gave it, beside a round stamp with its first letter, so two accounts
// of one app are told apart at a glance.

import LinkRecords
import Words

/// An app whose accounts can be connected.
public struct AppHead: Sendable, Equatable {
    /// The app, as the service names it.
    public let service: String
    /// What the owner calls it, such as Google Calendar.
    public let title: RecordText
    /// The icon it is drawn with.
    public let icon: AccountIcon

    init(service: String, title: String) {
        self.service = service
        self.title = RecordText(title)
        icon = accountEntry(service)?.icon ?? .other
    }

    init(_ offered: OfferedConnector) {
        self.init(service: offered.service, title: offered.title)
    }
}

/// An account as every page about it names it.
public struct AccountHead: Sendable, Equatable {
    /// The account's id, which every act about it names.
    public let server: String
    /// The app it is an account of.
    public let app: AppHead
    /// What the owner calls it.
    public let name: RecordText
    /// Whose it is, as its service says, or what the owner calls it when that
    /// isn't known.
    public let person: RecordText
    /// Whose it is, as its service says, or nil when that isn't known.
    public let address: RecordText?
    /// What its page says under its name: "Gmail, jo@larkspur.example". It
    /// leaves out an app the name says already, and is nil with nothing left.
    public let line: RecordText?
    /// What stands for it in a list: its name, or whose it is where its only
    /// name is its app's.
    public let short: RecordText
    /// Whose it is, for beside `short`, where that doesn't say it.
    public let shortPerson: RecordText?
    /// The account in one name, for a page of many things: "Gmail: Work".
    public let whole: RecordText
    /// The round mark beside its name.
    public let stamp: AccountStamp

    init(_ connector: Connector) {
        server = connector.server
        app = AppHead(service: connector.service, title: connector.title)
        name = RecordText(connector.name)
        person = RecordText(connector.address ?? connector.name)
        address = connector.address.map { RecordText($0) }
        let isNamed = connector.name != connector.title
        let about = [isNamed ? connector.title : nil, connector.address].compactMap { $0 }
        line = about.isEmpty ? nil : RecordText(about.joined(separator: ", "))
        short = isNamed ? name : person
        shortPerson = isNamed ? address : nil
        whole = RecordText(accountInWhole(connector.name, of: connector.title))
        stamp = AccountStamp(connector.name)
    }
}

/// The account an ask card says a call would be made in, and why that one.
public struct AskedAccountHead: Sendable, Equatable {
    /// The account's round mark.
    public let stamp: AccountStamp
    /// "Gmail: Work".
    public let line: RecordText
    /// Whose it is, as its service says. It has a line of its own, since a
    /// workspace's name is somebody else's words.
    public let person: RecordText?
    /// Why it is this account, where there was one to choose.
    public let why: ShownValue?

    /// The account as the question names it.
    public init(_ asked: AskedAccount) {
        stamp = AccountStamp(asked.name)
        line = RecordText(accountInWhole(asked.name, of: asked.app))
        person = asked.address.map { RecordText($0) }
        why = asked.why.map(AccountChoices.why.shown)
    }
}

/// "Gmail: Work", or the app alone for an account that has no name but its
/// app's, as a server of the owner's own.
private func accountInWhole(_ name: String, of app: String) -> String {
    name == app ? app : "\(app): \(name)"
}

/// The round mark of an account: its name's first letter on a colour. The
/// colour goes by the name, so "Work" looks the same in every app.
public struct AccountStamp: Sendable, Equatable {
    /// How many colours there are.
    public static let colours = 6

    /// The letter.
    public let letter: RecordText
    /// Which colour, from 0.
    public let colour: Int

    init(_ name: String) {
        letter = RecordText(name.first.map { $0.uppercased() } ?? "")
        colour = name.lowercased().unicodeScalars.reduce(0) {
            ($0 + Int($1.value)) % Self.colours
        }
    }
}

/// The app an account's id is of, for a record that carries the id alone. The
/// second account of an app has a number after the app's name: "gmail2".
func serviceOfAccount(_ server: String) -> String {
    let withoutNumber = server.reversed().drop(while: \.isNumber).reversed()
    let service = String(withoutNumber)
    return accountEntry(service) == nil ? server : service
}
