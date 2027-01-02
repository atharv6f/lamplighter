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
    /// Its app and whose it is, for a page that says neither elsewhere.
    public let appAndPerson: RecordText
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
        appAndPerson = RecordText(
            [connector.title, connector.address].compactMap { $0 }.joined(separator: ", "))
        short = isNamed ? name : person
        shortPerson = isNamed ? address : nil
        whole = RecordText(accountInWhole(connector.name, of: connector.title))
        stamp = AccountStamp(connector)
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

    /// The account as the question names it, with its mark among those of the
    /// accounts as they are now. One that isn't there has its letter.
    public init(_ asked: AskedAccount, stamps: [String: AccountStamp] = [:]) {
        stamp = stamps[asked.id] ?? AccountStamp(asked.name)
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

/// The round mark of an account: the picture the owner picked, or its name's
/// first letter, on a colour. With none picked the colour goes by the name, so
/// "Work" looks the same in every app.
public struct AccountStamp: Sendable, Equatable {
    /// The colours, in the order the owner picks from.
    public static let colours: [AccountColour] = [.olive, .plum, .amber, .teal, .blue, .rust]
    /// The pictures, in the order the owner picks from.
    public static let symbols: [AccountSymbol] = [
        .briefcase, .house, .buildings, .school, .person, .people,
        .heart, .bank, .bag, .plane, .code, .flask,
        .book, .palette, .music, .camera, .wrench, .leaf,
        .star, .flag, .shield, .bolt, .globe, .lamp,
    ]

    /// The letter.
    public let letter: RecordText
    /// The picture in its place. Nil for the letter, and for a picture this
    /// app doesn't know.
    public let symbol: AccountSymbol?
    /// Its colour.
    public let colour: AccountColour

    init(_ name: String, symbol: AccountSymbol? = nil, colour: AccountColour? = nil) {
        letter = RecordText(name.first.map { $0.uppercased() } ?? "")
        self.symbol = symbol.flatMap { Self.symbols.contains($0) ? $0 : nil }
        let byName = name.lowercased().unicodeScalars.reduce(0) {
            ($0 + Int($1.value)) % Self.colours.count
        }
        self.colour =
            colour.flatMap { Self.colours.contains($0) ? $0 : nil } ?? Self.colours[byName]
    }

    init(_ connector: Connector) {
        self.init(connector.name, symbol: connector.symbol, colour: connector.colour)
    }
}

/// The marks of the owner's accounts by their ids, once the accounts are read.
public func accountStamps(
    in accounts: ReadState<ConnectorListReturns>
) -> [String: AccountStamp] {
    guard case .loaded(let list) = accounts else { return [:] }
    return Dictionary(
        list.connectors.map { ($0.server, AccountStamp($0)) },
        uniquingKeysWith: { first, _ in first })
}

/// The app an account's id is of, for a record that carries the id alone. The
/// second account of an app has a number after the app's name: "gmail2".
func serviceOfAccount(_ server: String) -> String {
    let withoutNumber = server.reversed().drop(while: \.isNumber).reversed()
    let service = String(withoutNumber)
    return accountEntry(service) == nil ? server : service
}
